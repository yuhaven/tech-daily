"""Shared helpers: HTTP fetching, JSON I/O, star-count parsing."""

import html
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 DailyTechPulse/1.0"
)
TIMEOUT = 10


def http_get(url, timeout=TIMEOUT, *, attempts=2, limit=5_000_000):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json,text/html,application/rss+xml,*/*",
        },
    )
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read(limit + 1)
                if len(body) > limit:
                    raise ValueError("response exceeds size limit")
                return body
        except (OSError, urllib.error.URLError) as error:
            if attempt + 1 == attempts or (
                isinstance(error, urllib.error.HTTPError) and error.code < 500
            ):
                raise
            time.sleep(0.4)


def http_text(url, timeout=TIMEOUT):
    data = http_get(url, timeout)
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def fetch_json(url, timeout=TIMEOUT):
    return json.loads(http_get(url, timeout).decode("utf-8"))


def write_text(path, text):
    """Leave the previous snapshot or page intact on a failed write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.chmod(0o644)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def write_json(path, obj):
    write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def read_json(path, default=None):
    if not path.exists():
        return default if default is not None else {}
    return json.loads(path.read_text(encoding="utf-8"))


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def parse_stars(text):
    """Parse strings like '1,234', '12.3k', '1.2m' into an integer or None."""
    if not text:
        return None
    m = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*([km]?)", text, re.I)
    if not m:
        return None
    num = float(m.group(1).replace(",", ""))
    unit = m.group(2).lower()
    if unit == "k":
        num *= 1_000
    elif unit == "m":
        num *= 1_000_000
    return int(num)


def translate(text, target="zh-CN"):
    """Translate short text to Chinese via Google's public endpoint,
    with MyMemory as fallback. Returns None on failure (caller degrades)."""
    if not text or not text.strip():
        return None
    q = urllib.parse.quote(text[:500])

    google_url = (
        f"https://translate.googleapis.com/translate_a/single"
        f"?client=gtx&sl=auto&tl={target}&dt=t&q={q}"
    )
    try:
        raw = http_get(google_url, timeout=5, attempts=1)
        # The response may carry an XSSI prefix before the JSON array.
        start = raw.find(b"[")
        data = json.loads(raw[start:].decode("utf-8"))
        parts = [seg[0] for seg in data[0] if seg and seg[0]]
        result = "".join(parts).strip()
        if result:
            return result
    except Exception:  # noqa: BLE001 - fall through to MyMemory
        pass

    memory_url = (
        f"https://api.mymemory.translated.net/get?q={q}&langpair=en|{target}"
    )
    try:
        data = json.loads(http_get(memory_url, timeout=5, attempts=1))
        result = (data.get("responseData") or {}).get("translatedText") or ""
        if result and "MYMEMORY WARNING" not in result and result != "NO QUERY":
            return html.unescape(result).strip() or None
    except Exception:  # noqa: BLE001
        pass
    return None


def valid_url(url):
    if not isinstance(url, str) or re.search(r"[\x00-\x20\\]", url):
        return False
    try:
        parsed = urllib.parse.urlsplit(url)
        return parsed.scheme in ("https", "http") and bool(parsed.hostname)
    except ValueError:
        return False


def distinct(items, limit):
    """Keep the highest-ranked occurrence of a story, ignoring tracking tags."""
    seen = set()
    result = []
    for item in items:
        url = item.get("url")
        if not valid_url(url):
            continue
        parsed = urllib.parse.urlsplit(url)
        query = [(k, v) for k, v in urllib.parse.parse_qsl(parsed.query)
                 if not k.lower().startswith("utm_")]
        key = (parsed.netloc.lower(), parsed.path.rstrip("/"), tuple(query))
        if key not in seen:
            seen.add(key)
            result.append(item)
            if len(result) >= limit:
                break
    return result


def clean_translation(original, result):
    """Only fix known mistranslations when the corresponding tech term is present."""
    if not result:
        return None
    for pattern, wrong, right in (
        (r"\bLLMs?\b", "法学硕士", "大语言模型"),
        (r"\bCodex\b", "法典", "Codex"),
        (r"\bGemini\b", "双子座", "Gemini"),
        (r"\bCursor\b", "光标插件", "Cursor 插件"),
        (r"\bagents?\b", "代理商", "智能体"),
        (r"\bAI agents?\b", "人工智能代理", "AI 智能体"),
        (r"\bAI agents?\b", "AI 代理", "AI 智能体"),
        (r"^Show HN:", "显示 HN", "Show HN"),
    ):
        if re.search(pattern, original):
            result = result.replace(wrong, right)
    return result


def translate_groups(groups, previous, field):
    """Share work across lists, including repeated projects in different periods."""
    dest = field + "_zh"
    cache = {
        item[field]: item[dest]
        for rows in previous.values() for item in rows
        if item.get(field) and item.get(dest)
    }
    items = [item for rows in groups.values() for item in rows]
    missing = sorted({item[field] for item in items if item.get(field)} - cache.keys())
    with ThreadPoolExecutor(max_workers=4) as pool:
        cache.update(zip(missing, pool.map(translate, missing)))
    for item in items:
        original = item.get(field) or ""
        item[dest] = clean_translation(original, cache.get(original))
    print(f"[translation] {len(missing)} unique requests, "
          f"{sum(not cache[key] for key in missing)} unavailable")


def save_groups(filename, groups, *, nested=False):
    """Preserve good sections and their true timestamps when a source is empty."""
    path = DATA / filename
    old = read_json(path)
    previous = old.get("data", {}) if nested else old
    previous = {key: previous.get(key, []) for key in groups}
    translate_groups(groups, previous, "description" if nested else "title")
    now = now_iso()
    dates, stale, merged = {}, [], {}
    for key, rows in groups.items():
        if rows:
            dates[key] = now
        else:
            stale.append(key)
            dates[key] = old.get("updated_at", {}).get(key, old.get("generated_at"))
            print(f"[{filename}] {key} unavailable, keeping {len(previous[key])} items")
        merged[key] = rows or previous[key]
    snapshot = {
        "generated_at": now if any(groups.values()) else old.get("generated_at"),
        "updated_at": dates,
        "stale": stale,
    }
    if nested:
        snapshot["data"] = merged
    else:
        snapshot.update(merged)
    write_json(path, snapshot)
    return merged
