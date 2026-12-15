"""Translation QA and cache behaviour, all independent of Ollama and the network."""

import io
import json
import os
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import translation as tr


class QualityChecks(unittest.TestCase):
    def test_preserve_meaning(self):
        pairs = [
            ("up to 3x faster", "速度是原来的 3 倍"),
            ("up to 3x faster", "速度最高为 3"),
            ("No Docker required", "需要 Docker"),
            ("Does it work?", "它可以工作"),
            ("GPU memory: 4 GB", "显存为 4 MB"),
            ("A 99.9% reduction", "减少了 99.9"),
            ("Try Python 3.12", "试用 Python 3.13"),
            ("Calls GitHub Sponsors", "调用 GitHub"),
            ("SFO replica", "旧金山模型"),
            ("Company claims a breakthrough", "公司取得突破"),
            ("Turn the folder into one", "把该目录重组为一个。"),
            ("Original", "请打开 https://example.org"),
        ]
        for original, bad in pairs:
            with self.subTest(original=original, bad=bad):
                self.assertTrue(tr.issue(original, tr.clean_translation(original, bad)))

    def test_accurate_equivalents(self):
        pairs = [
            ("Can it run without Docker?", "不用 Docker 也能运行吗？"),
            ("GitHub Sponsors took a $1k fee on a $1k donation",
             "一笔 1,000 美元的捐款，GitHub Sponsors 收了 1,000 美元手续费"),
            ("up to 3x faster", "速度最高可达原来的 3 倍"),
            ("Try Python 3.12", "试用 Python 3.12"),
            ("SFO replica", "旧金山国际机场模型"),
            ("LLMs on PCs", "在个人电脑上运行大语言模型"),
            ("Blender UVs", "Blender 的 UV 展开"),
        ]
        for original, good in pairs:
            with self.subTest(original=original):
                self.assertEqual(tr.issue(original, good), "")

    def test_public_services_are_checked_individually(self):
        bad = json.dumps([[["要 Docker"]]]).encode()
        good = json.dumps({"responseStatus": 200, "responseData": {"translatedText": "无需 Docker"}}).encode()
        fetch = Mock(side_effect=[bad, good])
        self.assertEqual(tr.public_translation("No Docker", fetch), "无需 Docker")
        fetch = Mock(return_value=b'{"responseStatus": 429}')
        self.assertFalse(tr.public_translation("A short title", fetch))

    def test_clipped_news_does_not_guess_missing_words(self):
        row = {"title": "A story", "snippet": "This sentence ends here. An incomplete wor…"}
        self.assertEqual(tr.task_for(row, "snippet").text, "This sentence ends here.")
        row["snippet"] = "Half a sent…"
        self.assertEqual(tr.task_for(row, "snippet").text, "")

    def test_awkward_idioms_get_specific_revisions(self):
        self.assertIn("走红", tr.issue("A demo goes viral", "演示视频像病毒一样传播"))
        self.assertIn("AI", tr.issue("A vibe-coded app", "氛围编码的应用"))
        self.assertIn("重复", tr.issue("Wow!", "天哪天哪天哪！"))
        self.assertEqual(tr.issue("A new virus", "新病毒"), "")

    def test_title_context_includes_feed_slug_without_queries(self):
        row = {"title": "A new release", "snippet": "Subscribe to our newsletter.",
               "url": "https://example.org/2026/app-for-designers/?utm_source=ref#section"}
        task = tr.task_for(row, "title")
        self.assertEqual(task.context, "app for designers | Subscribe to our newsletter.")
        self.assertEqual(task.text, row["title"])

    def test_ollama_returns_ids_out_of_order(self):
        tasks = [tr.Task("title", "First"), tr.Task("title", "Second")]
        response = {"message": {"content": json.dumps({"t1": "第二条", "t0": "第一条"})}}
        with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(response).encode())):
            self.assertEqual(tr.ollama_batch(tasks, "test", 1), ["第一条", "第二条"])

    def test_later_batches_complete_before_individual_revisions(self):
        tasks = [tr.Task("title", "Version " + str(i)) for i in range(6)]
        replies = [["版本 0", "版本 1", "版本 9", "版本 3", "版本 4"], ["版本 5"], ["版本 2"]]
        with patch.object(tr, "ollama_batch", side_effect=replies) as batch:
            result = tr.model_translations(tasks, "test", time.monotonic() + 10)
        self.assertEqual(list(map(result.get, tasks)), ["版本 " + str(i) for i in range(6)])
        self.assertIsNone(batch.call_args_list[1].args[3])
        self.assertIn("数字", batch.call_args_list[2].args[3][tasks[2]])


class Cache(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, PULSE_MODEL="test", PULSE_PUBLIC_FALLBACK="0"))
        self.model = self.enterContext(patch.object(tr, "ollama_batch"))
        self.get = Mock(side_effect=AssertionError("public fallback disabled"))

    def apply(self, row, old=None, field="title"):
        tr.translate_groups({"a": [row]}, {"a": old or []}, field, self.get)
        return row.get(field + "_zh")

    def test_stale_machine_copy_is_retired_and_next_run_is_cached(self):
        previous = {"title": "Gemini Agent", "title_zh": "双子座特工"}
        self.model.return_value = ["Gemini 智能体"]
        row = {"title": "Gemini Agent"}
        self.assertEqual(self.apply(row, [previous]), "Gemini 智能体")
        self.assertEqual(self.apply({"title": row["title"]}, [row]), row["title_zh"])
        self.model.assert_called_once()

    def test_edited_copy_wins_across_periods_but_not_changed_text(self):
        editor = {"description": "A plugin", "description_zh": "本地插件", "description_zh_source": "edited"}
        machine = dict(editor, description_zh="一个插件", description_zh_source=tr.VERSION + ":public")
        self.assertEqual(self.apply({"description": "A plugin"}, [editor, machine], "description"), "本地插件")
        self.model.assert_not_called()
        self.model.return_value = ["新版本"]
        self.assertEqual(self.apply({"description": "A new release"}, [editor], "description"), "新版本")

    def test_source_chinese_and_code_do_not_need_network(self):
        self.assertEqual(self.apply({"title": "一个很好用的工具 | A useful tool"}), "一个很好用的工具")
        self.assertEqual(self.apply({"title": "A useful tool | 一个很好用的工具"}), "一个很好用的工具")
        self.assertIsNone(self.apply({"title": "DeepSeek-v4.1-Flash-1214"}))
        self.assertIsNone(self.apply({"title": "README.md"}))
        self.assertIsNone(self.apply({"title": "Show HN: my_script.py"}))
        self.assertIsNone(self.apply({"title": "中文题目"}))
        self.model.assert_not_called()

    def test_context_is_part_of_cache_key(self):
        old = {"title": "A new tool", "snippet": "A video editor", "title_zh": "新视频编辑器",
               "title_zh_source": "edited"}
        self.model.return_value = ["新的绘图工具"]
        self.assertEqual(self.apply({"title": old["title"], "snippet": "A drawing tool"}, [old]), "新的绘图工具")

    def test_model_fails_without_losing_valid_previous_translation(self):
        old = {"title": "New tool", "title_zh": "新工具", "title_zh_source": tr.VERSION + ":public"}
        self.model.side_effect = TimeoutError
        self.assertEqual(self.apply({"title": old["title"]}, [old]), "新工具")
        self.assertIsNone(self.apply({"title": "Another app"}))

    def test_reject_bad_result_after_retry(self):
        self.model.return_value = ["速度快 3 倍"]
        self.assertIsNone(self.apply({"title": "Up to 3x faster"}))
        self.assertEqual(self.model.call_count, 2)


if __name__ == "__main__":
    unittest.main()
