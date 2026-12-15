"""Fetch GitHub Trending (daily/weekly/monthly), with Search API fallback."""

import base64
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from html.parser import HTMLParser
from http.client import HTTPException

import common

TRENDING_URL = "https://github.com/trending?since={period}"
PERIODS = (("daily", 1), ("weekly", 7), ("monthly", 30))
MAX_ITEMS = 12


class TrendingParser(HTMLParser):
    """Extract repo cards from the github.com/trending HTML page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.repos = []
        self.cur = None
        self.in_h2 = False
        self.in_desc = False
        self.in_lang = False
        self.in_today = False
        self.in_total = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = a.get("class", "")
        if tag == "article" and "Box-row" in cls:
            self.cur = {
                "full_name": "",
                "url": "",
                "description": "",
                "language": None,
                "stars_today": None,
                "stars_total": None,
                "_today_raw": "",
                "_total_raw": "",
            }
            return
        if self.cur is None:
            return
        if tag == "h2":
            self.in_h2 = True
        elif tag == "a" and self.in_h2:
            href = a.get("href", "")
            if href.startswith("/") and href.count("/") == 2:
                self.cur["url"] = href
                self.cur["full_name"] = href.strip("/")
        elif tag == "p" and "col-9" in cls:
            self.in_desc = True
        elif tag == "span" and a.get("itemprop") == "programmingLanguage":
            self.in_lang = True
        elif tag == "span" and "float-sm-right" in cls:
            self.in_today = True
        elif tag == "a" and a.get("href", "").endswith("/stargazers"):
            self.in_total = True

    def handle_data(self, data):
        if self.cur is None:
            return
        if self.in_desc:
            self.cur["description"] += data
        elif self.in_lang:
            self.cur["language"] = (self.cur["language"] or "") + data
        elif self.in_today:
            self.cur["_today_raw"] += data
        elif self.in_total:
            self.cur["_total_raw"] += data

    def handle_endtag(self, tag):
        if tag == "article" and self.cur is not None:
            c = self.cur
            c["description"] = _clean(c["description"])
            c["language"] = _clean(c["language"]) or None
            c["stars_today"] = common.parse_stars(c["_today_raw"])
            c["stars_total"] = common.parse_stars(c["_total_raw"])
            c.pop("_today_raw", None)
            c.pop("_total_raw", None)
            if c["full_name"]:
                self.repos.append(c)
            self.cur = None
            self.in_h2 = self.in_desc = self.in_lang = False
            self.in_today = self.in_total = False
            return
        if self.cur is None:
            return
        if tag == "h2":
            self.in_h2 = False
        elif tag == "a":
            self.in_total = False
        elif tag == "p":
            self.in_desc = False
        elif tag == "span":
            self.in_lang = False
            self.in_today = False


def _clean(text):
    return re.sub(r"\s+", " ", text or "").strip()


def search_fallback(days):
    """Official Search API fallback: repos created in the period, sorted by stars."""
    since = (date.today() - timedelta(days=days)).isoformat()
    url = (
        "https://api.github.com/search/repositories"
        f"?q=created:>{since}&sort=stars&order=desc&per_page={MAX_ITEMS}"
    )
    data = common.fetch_json(url)
    items = []
    for r in data.get("items", []):
        items.append(
            {
                "full_name": r["full_name"],
                "url": "/" + r["full_name"],
                "description": r.get("description") or "",
                "language": r.get("language"),
                "stars_today": None,
                "stars_total": r.get("stargazers_count"),
                "source": "search",
            }
        )
    return items


def collect_period(period, days):
    try:
        html = common.http_text(TRENDING_URL.format(period=period))
        parser = TrendingParser()
        parser.feed(html)
        repos = parser.repos[:MAX_ITEMS]
        if not repos:
            raise ValueError("no repo cards parsed")
        return repos
    except Exception as exc:  # noqa: BLE001 - deliberate global fallback
        print(f"[github] {period} trending failed ({exc}); using Search API fallback")
        try:
            return search_fallback(days)
        except Exception as error:
            print(f"[github] {period} search failed: {error}")
            return []


def fetch_avatar(owner):
    """Only cache small raster avatars. The site never contacts GitHub on load."""
    try:
        body = common.http_get(f"https://github.com/{owner}.png?size=64",
                               timeout=6, attempts=1, limit=16_384)
        if body.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif body.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        else:
            return None
        return f"data:{mime};base64," + base64.b64encode(body).decode("ascii")
    except (HTTPException, OSError, ValueError):
        return None


def cache_avatars(groups):
    owners = {r["full_name"].split("/")[0] for rows in groups.values() for r in rows}
    owners = sorted(owner for owner in owners if re.fullmatch(r"[\w-]+", owner))
    path = common.DATA / "avatars.json"
    cache = common.read_json(path)
    missing = [owner for owner in owners if owner not in cache]
    with ThreadPoolExecutor(max_workers=5) as pool:
        cache.update(zip(missing, pool.map(fetch_avatar, missing)))
    common.write_json(path, {owner: cache[owner] for owner in owners if cache.get(owner)})


def main():
    groups = {}
    for period, days in PERIODS:
        groups[period] = collect_period(period, days)
        print(f"[github] {period}: {len(groups[period])} repos")
    merged = common.save_groups("github_trending.json", groups, nested=True)
    cache_avatars(merged)


if __name__ == "__main__":
    main()
