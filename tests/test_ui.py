"""Render inventory safely, even without the optional Gradio dependency."""

import asyncio
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from campus_lost_found import repository, service, ui


class DeskTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "desk.sqlite3"
        repository.init_db(self.db)

    def test_inventory_escapes_descriptions_and_feedback(self):
        service.report_found(self.db, "水壺", "餐廳", "<b>紅色</b> & 藍色")
        _, items, _ = ui._snapshot(self.db, ui.ALL_CATEGORIES, ui.ALL_LOCATIONS)
        self.assertIn("&lt;b&gt;紅色&lt;/b&gt; &amp; 藍色", items)
        self.assertNotIn("<b>", items)
        html = ui._feedback({"ok": False, "message": "<b>輸入錯誤</b>"})
        self.assertIn('role="status"', html)
        self.assertNotIn("<b>", html)

    def test_filters_do_not_change_overall_totals_or_expose_names(self):
        service.report_found(self.db, "雨傘", "教室", "短傘")
        service.report_found(self.db, "錢包", "宿舍", "黑色皮夾")
        service.claim(self.db, 1, "private-name")
        summary, items, totals = ui._snapshot(self.db, "雨傘", ui.ALL_LOCATIONS)
        self.assertIn("目前沒有符合", items)
        self.assertIn("<strong>2</strong>", summary)
        self.assertIn("<td>錢包</td>", totals)
        self.assertNotIn("private-name", summary + items + totals)
        refreshed = ui._snapshot(self.db, ui.ALL_CATEGORIES, "宿舍")
        self.assertEqual(refreshed[0], summary)
        self.assertIn("黑色皮夾", refreshed[1])
        self.assertNotIn("短傘", refreshed[1])

    @unittest.skipUnless(
        importlib.util.find_spec("gradio"), "install the web extra to build the UI"
    )
    def test_build_and_launch_on_loopback_only(self):
        async def build_desk():
            # Supply one managed loop for Gradio's locks and events during construction.
            ui.launch(self.db, 8091)

        gr = ui._gradio()
        with patch.object(gr.Blocks, "launch") as launch:
            asyncio.run(build_desk())
        params = launch.call_args.kwargs
        self.assertEqual(params["server_name"], "127.0.0.1")
        self.assertEqual(params["server_port"], 8091)
        self.assertFalse(params["share"])
        self.assertFalse(params["run_history"])
        self.assertIn(str(self.db), params["blocked_paths"])
        self.assertTrue(params["css_paths"][0].is_file())
