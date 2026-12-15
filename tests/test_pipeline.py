"""Offline regression tests. Network calls are replaced with source fixtures."""

import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import collect_github as github
import collect_news as news
import collect_tools as tools
import common
import generate_site as site
import translation


class Collectors(unittest.TestCase):
    def test_trending(self):
        parser = github.TrendingParser()
        parser.feed("""
            <article class="Box-row">
            <h2><a href="/org/project">org / project</a></h2>
            <p class="col-9">A &amp; B <strong>tool</strong></p>
            <span itemprop="programmingLanguage">Python</span>
            <a href="/org/project/stargazers">12.3k</a>
            <span class="float-sm-right">1,234 stars this week</span>
            </article>
        """)
        self.assertEqual(parser.repos, [{
            "full_name": "org/project", "url": "/org/project",
            "description": "A & B tool", "language": "Python",
            "stars_total": 12300, "stars_today": 1234,
        }])
        self.assertEqual(common.parse_stars("1.2M"), 1200000)
        self.assertIsNone(common.parse_stars("unavailable, retry"))

    def test_search_fallback_has_no_period_growth(self):
        api = {"items": [{"full_name": "a/b", "stargazers_count": 42}]}
        with patch.object(common, "http_text", return_value=""), patch.object(
            common, "fetch_json", return_value=api
        ):
            row = github.collect_period("monthly", 30)[0]
        self.assertIsNone(row["stars_today"])
        self.assertEqual(site.normalize(row, "monthly")["source"], "search")
        self.assertEqual(row["stars_total"], 42)

    def test_both_github_sources_down(self):
        with patch.object(common, "http_get", side_effect=TimeoutError):
            self.assertEqual(github.collect_period("weekly", 7), [])

    def test_rss_and_atom(self):
        rss = """<rss><channel><item><title>AI &amp; data</title>
            <link>https://example.com/story</link>
            <pubDate>Tue, 15 Dec 2026 08:00:00 GMT</pubDate>
            <description><![CDATA[<p>One &amp; two</p>]]></description>
            </item></channel></rss>"""
        atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
            <title>AI &amp; data</title><link rel="alternate" href="https://example.com/story"/>
            <link rel="self" href="https://example.com/rss"/>
            <updated>2026-12-15T16:00:00+08:00</updated>
            <summary>One &amp; two</summary></entry></feed>"""
        with patch.object(common, "http_text", side_effect=[rss, atom, "bad xml"]):
            first = news.parse_feed("RSS", "")[0]
            second = news.parse_feed("Atom", "")[0]
            self.assertEqual(news.parse_feed("Bad", ""), [])
        for field in ("title", "url", "time", "snippet"):
            self.assertEqual(first[field], second[field])
        self.assertEqual(first["snippet"], "One & two")
        self.assertGreater(first["time"], 0)

    def test_hn_filter_and_ranking(self):
        stories = [
            dict(id=1, type="story", title="OpenAI news", score=3),
            dict(id=2, type="story", title="LLMs at work", score=15),
            dict(id=3, type="story", title="Agent Orange", score=30),
            dict(id=4, type="story", title="AI", score=25, dead=True),
        ]
        with patch.object(common, "fetch_json", return_value=range(4)), patch.object(
            news, "fetch_hit", side_effect=lambda i: stories[i]
        ):
            rows = news.collect_hn_ai()
        self.assertEqual([row["id"] for row in rows], [2, 1])
        self.assertTrue(rows[0]["url"].endswith("?id=2"))
        self.assertFalse(news.is_ai("a reagent"))

    def test_algolia_preserves_discussion_id_and_deduplicates(self):
        hit = dict(title="Example", url="https://example.org/item", points=30, objectID="5")
        better = dict(hit, points=40, objectID="6", url=hit["url"] + "?utm_source=feed")
        rows = tools.to_items([hit, better, dict(hit, url="invalid")])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["id"], 6)
        self.assertEqual(rows[0]["points"], 40)
        self.assertEqual(rows[0]["domain"], "example.org")

    def test_translation_glossary_requires_original_term(self):
        self.assertEqual(translation.clean_translation("LLMs", "法学硕士"), "大语言模型")
        self.assertEqual(translation.clean_translation("Law degree", "法学硕士"), "法学硕士")
        self.assertEqual(translation.clean_translation("Codex skills", "法典技能"), "Codex 技能")

    def test_http_retries_once(self):
        with patch("urllib.request.urlopen", side_effect=TimeoutError) as opener, patch("time.sleep"):
            with self.assertRaises(TimeoutError):
                common.http_get("https://example.org")
            self.assertEqual(opener.call_count, 2)


class Snapshots(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, PULSE_MODEL="off", PULSE_PUBLIC_FALLBACK="1"))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(common, "DATA", self.root))
        self.path = self.root / "news.json"

    def test_previous_timestamp_survives_repeated_partial_failure(self):
        previous = {
            "generated_at": "2026-01-01T12:30:00Z",
            "hn": [{"title": "cached", "title_zh": "翻译", "url": "https://example.org/old"}],
            "media": [],
        }
        common.write_json(self.path, previous)
        with patch.object(translation, "public_translation", return_value="译文") as translate:
            for _ in range(2):
                common.save_groups("news.json", {
                    "hn": [], "media": [{"title": "new", "url": "https://example.org/new"}],
                })
        current = common.read_json(self.path)
        self.assertEqual(current["hn"], previous["hn"])
        self.assertEqual(current["updated_at"]["hn"], previous["generated_at"])
        self.assertEqual(current["stale"], ["hn"])
        self.assertEqual(translate.call_count, 1)
        self.assertIn("沿用", site.build_page({}, current, {}))

    def test_nested_reuse_and_recovery(self):
        with patch.object(translation, "public_translation", return_value="译文") as translate:
            groups = {"daily": [{"description": "one"}], "weekly": [{"description": "one"}]}
            common.save_groups("news.json", groups, nested=True)
            old = common.read_json(self.path)
            common.save_groups("news.json", {"daily": [], "weekly": []}, nested=True)
            stale = common.read_json(self.path)
            self.assertEqual(stale["data"], old["data"])
            self.assertEqual(stale["generated_at"], old["generated_at"])
            common.save_groups("news.json", groups, nested=True)
            self.assertEqual(common.read_json(self.path)["stale"], [])
            self.assertEqual(translate.call_count, 1)

    def test_write_failure_keeps_old_page(self):
        self.path.write_text("previous")
        with patch("os.replace", side_effect=OSError):
            with self.assertRaises(OSError):
                common.write_text(self.path, "new")
        self.assertEqual(self.path.read_text(), "previous")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_empty_build_does_not_clobber_page(self):
        output = self.root / "index.html"
        output.write_text("previous")
        with patch.object(common, "ROOT", self.root), self.assertRaises(ValueError):
            site.main()
        self.assertEqual(output.read_text(), "previous")

    def test_complete_outage_keeps_all_seven_lists_readable(self):
        updated = "2026-11-30T16:10:00Z"
        repo = {"full_name": "org/reader", "description": "Demo", "stars_today": 5}
        story = {"title": "Example", "url": "https://example.org/"}
        common.write_json(self.root / "github_trending.json", {
            "generated_at": updated, "data": {key: [repo] for key in site.PERIODS},
        })
        common.write_json(self.root / "ai_news.json", {
            "generated_at": updated, "hn": [story], "media": [story],
        })
        common.write_json(self.root / "tools.json", {
            "generated_at": updated, "showhn": [story], "hot": [story],
        })
        with patch.object(common, "ROOT", self.root), patch.object(
            common, "http_get", side_effect=TimeoutError
        ):
            github.main()
            news.main()
            tools.main()
            site.main()
        page = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertIn("2026 年 12 月 01 日", page)
        self.assertIn("org/reader", page)
        self.assertEqual(page.count("沿用"), 7)


class Rendering(unittest.TestCase):
    def test_data_is_inert_and_invalid_links_are_skipped(self):
        title = '</script><b>"Hello"</b> & 你好'
        news = {"hn": [
            {"url": "https://example.com/?a=1&b=2", "title": title},
            {"url": "invalid", "title": "discard"},
        ]}
        page = site.build_page({}, news, {})
        self.assertNotIn(title, page)
        self.assertIn("&lt;/script&gt;", page)
        payload = re.search(r'id="data">(.*?)</script>', page, re.S).group(1)
        self.assertEqual([r["title"] for r in json.loads(payload)["groups"]["hn"]], [title])
        self.assertNotIn("<script src=", page)
        self.assertNotIn("@icon(", page)

    def test_timestamps_and_legacy_snapshot(self):
        self.assertEqual(site.timestamp("bad"), 0)
        self.assertEqual(site.timestamp("1970-01-01T00:01:00Z"), 60)
        self.assertEqual(site.timestamp(60), 60)
        repo = {"full_name": "org/test", "stars_today": 0, "stars_total": 180}
        gh = {"generated_at": "2026-12-14T18:50:00Z", "data": {"weekly": [repo]}}
        groups, updated, _ = site.prepare(gh, {}, {})
        self.assertGreater(updated, 0)
        self.assertEqual(groups["weekly"][0]["growth"], 0)
        self.assertIn("2026 年 12 月 15 日", site.build_page(gh, {}, {}))

    def test_current_build_is_reproducible_and_includes_all_groups(self):
        inputs = [common.read_json(common.DATA / (key + ".json")) for key in
                  ("github_trending", "ai_news", "tools", "avatars")]
        page = site.build_page(*inputs)
        self.assertEqual(page, site.build_page(*inputs))
        payload = json.loads(re.search(r'id="data">(.*?)</script>', page, re.S).group(1))
        self.assertEqual(set(payload["groups"]), set(site.SECTIONS))
        self.assertRegex(page, r"data:image/webp;base64,[\w+/]+=*")


if __name__ == "__main__":
    unittest.main()
