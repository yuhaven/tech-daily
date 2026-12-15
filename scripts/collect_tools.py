"""Collect high-scoring Show HN releases and discussions over the same 30 days."""

from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlsplit

import common

TOP_N = 12
WINDOW_DAYS = 30


def to_items(hits):
    items = []
    for hit in hits:
        title = (hit.get("title") or "").strip()
        story_id = hit.get("objectID")
        if not title or not str(story_id).isdigit():
            continue
        url = hit.get("url") or f"https://news.ycombinator.com/item?id={story_id}"
        if not common.valid_url(url):
            continue
        items.append({
            "id": int(story_id),
            "title": title,
            "url": url,
            "domain": urlsplit(url).netloc.removeprefix("www."),
            "points": hit.get("points") or 0,
            "comments": hit.get("num_comments") or 0,
            "author": hit.get("author") or "",
            "time": hit.get("created_at") or "",
        })
    items.sort(key=lambda item: item["points"], reverse=True)
    return common.distinct(items, TOP_N)


def collect(tag):
    since = datetime.now(timezone.utc) - timedelta(days=WINDOW_DAYS)
    filters = f"created_at_i>{int(since.timestamp())}"
    if tag == "story":
        filters += ",points>100"
    query = urlencode({"tags": tag, "hitsPerPage": 100, "numericFilters": filters})
    try:
        data = common.fetch_json(f"https://hn.algolia.com/api/v1/search?{query}")
        return to_items(data["hits"])
    except Exception as exc:
        print(f"[tools] {tag} unavailable: {exc}")
        return []


def main():
    groups = {"showhn": collect("show_hn"), "hot": collect("story")}
    print(f"[tools] Show HN: {len(groups['showhn'])}, discussions: {len(groups['hot'])}")
    common.save_groups("tools.json", groups)


if __name__ == "__main__":
    main()
