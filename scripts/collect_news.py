"""Collect AI news: Hacker News top stories (points = heat) + major media RSS."""

import html
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import common

HN_TOP_URL = "https://hacker-news.firebaseio.com/v0/topstories.json"
HN_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{}.json"
HN_DISCUSS = "https://news.ycombinator.com/item?id={}"
TOP_STORY_LIMIT = 120
TOP_AI_RESULTS = 12

FEEDS = [
    ("TechCrunch", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("VentureBeat", "https://venturebeat.com/category/ai/feed/"),
    ("The Verge", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("MIT Tech Review", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    ("Ars Technica", "https://feeds.arstechnica.com/arstechnica/index"),
]
MEDIA_PER_SOURCE = 4
MEDIA_TOTAL = 10

AI_KEYWORDS = [
    r"\bai\b",
    r"artificial intelligence",
    r"openai",
    r"anthropic",
    r"claude",
    r"gpt-?\d?",
    r"\bllms?\b",
    r"large language model",
    r"language model",
    r"machine learning",
    r"deep learning",
    r"neural network",
    r"foundation model",
    r"gemini",
    r"deepmind",
    r"transformer",
    r"\bagents?\b(?!\s+orange\b)",
    r"chatbot",
    r"stable diffusion",
    r"diffusion model",
    r"computer vision",
    r"\bnlp\b",
    r"natural language",
    r"\brag\b",
    r"fine-?tun",
    r"generative",
    r"copilot",
    r"mistral",
    r"llama",
    r"multimodal",
    r"inference",
    r"\bgpu\b",
    r"nvidia",
    r"hallucinat",
    r"embedding",
    r"vector database",
    r"augmented generation",
]
AI_RE = re.compile("|".join(f"(?:{k})" for k in AI_KEYWORDS), re.I)


def is_ai(text):
    return bool(AI_RE.search(text or ""))


def fetch_hit(item_id):
    try:
        return common.fetch_json(HN_ITEM_URL.format(item_id), timeout=5)
    except Exception:  # noqa: BLE001
        return None


def collect_hn_ai():
    try:
        ids = common.fetch_json(HN_TOP_URL)[:TOP_STORY_LIMIT]
    except Exception as exc:  # noqa: BLE001
        print(f"[news] HN top stories failed: {exc}")
        return []
    items = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        raw = list(pool.map(fetch_hit, ids))
    for item in raw:
        if not isinstance(item, dict) or item.get("type") != "story" or not item.get("id"):
            continue
        if item.get("dead") or item.get("deleted"):
            continue
        title = (item.get("title") or "").strip()
        if not title or not is_ai(title):
            continue
        url = item.get("url") or HN_DISCUSS.format(item["id"])
        if not common.valid_url(url):
            continue
        domain = urlparse(url).netloc.removeprefix("www.")
        items.append(
            {
                "id": item["id"],
                "title": title,
                "url": url,
                "domain": domain or "news.ycombinator.com",
                "points": item.get("score") or 0,
                "comments": item.get("descendants") or 0,
                "author": item.get("by") or "",
                "time": item.get("time") or 0,
            }
        )
    items.sort(key=lambda x: x["points"], reverse=True)
    return common.distinct(items, TOP_AI_RESULTS)


def strip_html(text):
    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_date(text):
    try:
        dt = parsedate_to_datetime(text)
    except (TypeError, ValueError, OverflowError):
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp())


def parse_feed(name, feed_url):
    """RSS 2.0 and Atom (including default namespaces and alternate links)."""
    try:
        root = ET.fromstring(common.http_text(feed_url))
        items = []
        for entry in root.iter():
            if entry.tag.split("}")[-1] not in {"item", "entry"}:
                continue
            fields = {}
            for node in entry:
                key = node.tag.split("}")[-1]
                if key == "link" and node.get("rel", "alternate") != "alternate":
                    continue
                fields[key] = (node.get("href") or "".join(node.itertext())).strip()
            title = strip_html(fields.get("title"))
            link = fields.get("link")
            if not title or not common.valid_url(link):
                continue
            if name == "Ars Technica" and not is_ai(title):
                continue
            pub = fields.get("pubDate") or fields.get("published") or fields.get("updated", "")
            snippet = strip_html(fields.get("description") or fields.get("summary"))
            items.append({
                "title": title,
                "url": link,
                "source": name,
                "published": pub,
                "time": parse_date(pub),
                "snippet": snippet[:240].rstrip() + ("…" if len(snippet) > 240 else ""),
            })
        items.sort(key=lambda item: item["time"], reverse=True)
        return common.distinct(items, MEDIA_PER_SOURCE)
    except Exception as exc:
        print(f"[news] feed {name} failed: {exc}")
        return []


def collect_media():
    with ThreadPoolExecutor(max_workers=5) as pool:
        lists = pool.map(lambda feed: parse_feed(*feed), FEEDS)
        stories = [item for group in lists for item in group]
    stories.sort(key=lambda item: item["time"], reverse=True)
    return common.distinct(stories, MEDIA_TOTAL)


def main():
    groups = {"hn": collect_hn_ai(), "media": collect_media()}
    print(f"[news] HN: {len(groups['hn'])}, media: {len(groups['media'])}")
    common.save_groups("ai_news.json", groups)


if __name__ == "__main__":
    main()
