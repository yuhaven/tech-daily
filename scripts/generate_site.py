"""Build the portable Daily Tech Pulse reader. No network access during rendering."""

import base64
import html
import json
import re
from datetime import datetime, timedelta, timezone
from string import Template

import common

WEB = common.ROOT / "web"
BJ_TZ = timezone(timedelta(hours=8))
PERIODS = {"daily": "今日", "weekly": "本周", "monthly": "本月"}
SECTIONS = {
    **{key: f"GitHub 趋势 · {label}" for key, label in PERIODS.items()},
    "hn": "AI 前沿 · Hacker News",
    "media": "AI 前沿 · 媒体报道",
    "showhn": "技术与工具 · Show HN",
    "hot": "技术与工具 · 热门讨论",
}
LANG_COLORS = {
    "Python": "#3572A5",
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "Rust": "#dea584",
    "Go": "#00ADD8",
    "C++": "#f34b7d",
    "C": "#555555",
    "C#": "#178600",
    "Java": "#b07219",
    "Swift": "#F05138",
    "Kotlin": "#A97BFF",
    "Ruby": "#701516",
    "PHP": "#4F5D95",
    "Shell": "#89e051",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "Vue": "#41b883",
    "Svelte": "#ff3e00",
    "Solidity": "#AA6746",
    "Zig": "#ec915c",
}


def timestamp(value):
    """Support both HN Unix seconds and ISO dates, independent of build timezone."""
    try:
        if isinstance(value, str):
            dt = datetime.fromisoformat(value)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        else:
            dt = datetime.fromtimestamp(value, timezone.utc)
        return int(dt.timestamp())
    except (TypeError, ValueError, OSError, OverflowError):
        return 0


def number(value):
    return value if type(value) is int and value >= 0 else None


def normalize(item, group):
    repo = group in PERIODS
    title = (item.get("full_name" if repo else "title") or "").strip()
    url = f"https://github.com/{title}" if repo else item.get("url")
    if not title or not common.valid_url(url):
        return None
    if repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", title):
        return None
    field = "description" if repo else "title"
    original = item.get(field) or ""
    translated = item.get(field + "_zh") or ""
    if original == translated:
        translated = ""
    record = dict(group=group, title=title, url=url, zh=translated)
    if repo:
        language = item.get("language") or ""
        record.update(
            description=original, language=language,
            source=item.get("source", "trending"),
            color=LANG_COLORS.get(language, "#8791a3"),
            stars=number(item.get("stars_total")), growth=number(item.get("stars_today")),
        )
    else:
        record.update(
            time=timestamp(item.get("time")), source=item.get("source") or "Hacker News",
            domain=item.get("domain") or "", excerpt=item.get("snippet") or "",
            excerptZh=item.get("snippet_zh") or "",
            points=number(item.get("points")), comments=number(item.get("comments")),
            id=number(item.get("id")),
        )
    return record


def prepare(github, news, tools):
    groups, warnings, updates = {}, [], []
    for key, label in SECTIONS.items():
        if key in PERIODS:
            source = github
        elif key in ("hn", "media"):
            source = news
        else:
            source = tools
        rows = source.get("data", source).get(key, [])
        items = [normalize(row, key) for row in rows if isinstance(row, dict)]
        groups[key] = [item for item in items if item]
        updated = timestamp(source.get("updated_at", {}).get(key, source.get("generated_at")))
        if updated and groups[key]:
            updates.append(updated)
        if not groups[key]:
            warnings.append(f"{label} 暂无数据")
        elif key in source.get("stale", []):
            when = datetime.fromtimestamp(updated, BJ_TZ).strftime("%m-%d %H:%M") if updated else "上次"
            warnings.append(f"{label} 沿用{when}的快照")
        for record in groups[key]:
            record["updated"] = updated
    return groups, max(updates, default=0), warnings


def fallback(groups):
    """Make all lists and links available to readers without JavaScript."""
    output = []
    for key, records in groups.items():
        output.append(f"<h2>{SECTIONS[key]}</h2><ol>")
        for row in records:
            text = row["zh"] or row.get("description", "")
            output.append(
                f'<li><a href="{html.escape(row["url"])}">{html.escape(row["title"])}</a>'
                f'<p>{html.escape(text)}</p></li>'
            )
        output.append("</ol>")
    return "\n".join(output)


def build_page(github, news, tools, avatars=None):
    groups, updated, warnings = prepare(github, news, tools)
    if not any(groups.values()):
        raise ValueError("No valid items. Keeping the last generated page.")
    date = datetime.fromtimestamp(updated, BJ_TZ)
    template = (WEB / "page.html").read_text(encoding="utf-8")
    template = re.sub(
        r"@icon\(([\w-]+)\)",
        r'<svg class="icon" aria-hidden="true"><use href="#i-\1"></use></svg>',
        template,
    )
    payload = json.dumps(
        dict(groups=groups, avatars=avatars or {}, periods=PERIODS, labels=SECTIONS),
        ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    ).replace("<", r"\u003c")
    return Template(template).substitute(
        favicon=base64.b64encode((WEB / "favicon.svg").read_bytes()).decode("ascii"),
        css=(WEB / "reader.css").read_text(encoding="utf-8"),
        wave=base64.b64encode((WEB / "pulse.webp").read_bytes()).decode("ascii"),
        icons=(WEB / "icons.svg").read_text(encoding="utf-8"),
        license=(WEB / "LICENCE-lucide.txt").read_text(encoding="utf-8"),
        js=(WEB / "reader.js").read_text(encoding="utf-8"),
        payload=payload, fallback=fallback(groups),
        date=date.strftime("%Y 年 %m 月 %d 日") if updated else "日期未知",
        weekday="星期" + "一二三四五六日"[date.weekday()] if updated else "",
        clock=date.strftime("%H:%M 更新") if updated else "更新时间未知",
        repos=len(groups["daily"]), news=len(groups["hn"] + groups["media"]),
        tools=len(groups["showhn"] + groups["hot"]),
        warning=f'<p class="warning">{" · ".join(warnings)}</p>' if warnings else "",
    )


def main():
    page = build_page(*(
        common.read_json(common.DATA / f"{name}.json")
        for name in ("github_trending", "ai_news", "tools", "avatars")
    ))
    out = common.ROOT / "index.html"
    common.write_text(out, page)
    print(f"[site] wrote {out} ({len(page.encode('utf-8')):,} bytes)")


if __name__ == "__main__":
    main()
