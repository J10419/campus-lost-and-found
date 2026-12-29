"""Exercise the public entry point with real, isolated processes."""

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from campus_lost_found import cli


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "服務台 1" / "登記.sqlite3"

    def invoke(self, *args, expected=0):
        env = {key: value for key, value in os.environ.items() if key != "GROQ_API_KEY"}
        result = subprocess.run(
            [sys.executable, "-X", "utf8", "-m", "campus_lost_found", "--db", str(self.db), *args],
            capture_output=True,
            encoding="utf-8",
            env=env,
            timeout=30,
        )
        self.assertEqual(result.returncode, expected, result.stderr + result.stdout)
        self.assertNotIn("Traceback", result.stderr)
        return result

    def json_output(self, *args, expected=0):
        return json.loads(self.invoke("--json", *args, expected=expected).stdout)

    def test_piped_output_is_utf8_even_without_python_utf8_mode(self):
        env = {key: value for key, value in os.environ.items() if key != "PYTHONIOENCODING"}
        result = subprocess.run(
            [sys.executable, "-X", "utf8=0", "-m", "campus_lost_found", "--help"],
            capture_output=True,
            env=env,
            timeout=15,
            check=True,
        )
        self.assertIn("校園失物招領", result.stdout.decode("utf-8"))

    def test_report_search_claim_stats_in_separate_processes(self):
        item = self.json_output("report", "眼鏡", "圖書館", "-d", "細框")
        number = str(item["data"]["id"])
        self.assertEqual(
            self.json_output("search", "-c", "眼鏡", "-l", "圖書館")["data"]["items"][0][
                "description"
            ],
            "細框",
        )
        self.assertIn("已完成認領", self.invoke("claim", number, "--name", "A12").stdout)
        self.assertEqual(self.json_output("search")["data"]["items"], [])
        self.assertIn("眼鏡\t1\t0\t1", self.invoke("stats").stdout)
        again = self.json_output("claim", number, "-n", "B", expected=1)
        self.assertFalse(again["ok"])
        self.assertNotIn("A12", again["message"])

    def test_message_search_is_offline_by_default(self):
        self.invoke("message", "我在停車場撿到錢包")
        result = self.json_output("message", "有人撿到我的錢包嗎？")
        self.assertEqual(result["data"]["items"][0]["location"], "停車場")

    def test_fails_cleanly_without_optional_model_configuration(self):
        result = self.json_output("message", "找雨傘", "--groq-model", "example", expected=1)
        self.assertIn("Groq", result["message"])
        self.assertIsNone(result["data"])

    def test_text_errors_use_stderr(self):
        result = self.invoke("claim", "15", "--name", "A", expected=1)
        self.assertEqual(result.stdout, "")
        self.assertIn("找不到編號", result.stderr)

    def test_invalid_arguments_do_not_create_a_database(self):
        for args in (
            ("report", "筆", "宿舍"),
            ("--json", "web"),
            ("web", "--port", "0"),
            ("web", "--port", "65536"),
        ):
            with self.subTest(args=args):
                self.invoke(*args, expected=2)
        self.assertFalse(self.db.exists())

    def test_database_open_errors_have_structured_output(self):
        self.db.mkdir(parents=True)
        result = self.json_output("stats", expected=1)
        self.assertFalse(result["ok"])
        self.assertTrue(result["message"])

    def test_data_directory_does_not_depend_on_current_directory(self):
        root = self.db.parent.resolve()
        if sys.platform == "darwin":
            with patch("pathlib.Path.home", return_value=root):
                path = cli.default_database()
            expected = root / "Library" / "Application Support"
        else:
            key = "LOCALAPPDATA" if os.name == "nt" else "XDG_DATA_HOME"
            with patch.dict(os.environ, {key: str(root)}):
                path = cli.default_database()
            expected = root
        self.assertEqual(path, expected / "campus-lost-and-found" / "items.sqlite3")
