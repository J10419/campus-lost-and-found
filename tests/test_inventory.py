"""Regression tests for persistent inventory, including competing desk operators."""

import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

from campus_lost_found import repository as repo
from campus_lost_found import service
from campus_lost_found.config import CATEGORIES, LOCATIONS, MAX_DESCRIPTION, MAX_ITEM_ID, MAX_NAME


class StorageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "失物.sqlite3"

    def test_creates_nested_directory_and_persists_between_runs(self):
        db = self.db.parent / "desk" / self.db.name
        repo.init_db(db)
        service.report_found(db, "雨傘", "餐廳", "藍色")
        service.report_found(db, "眼鏡", "宿舍")
        service.claim(db, 1, "R17")
        original = repo.get_item(db, 1)
        repo.init_db(db)
        self.assertEqual(repo.get_item(db, 1), original)
        self.assertTrue(original["registered_at"])
        self.assertTrue(original["claimed_at"])
        self.assertEqual([item["id"] for item in repo.find_items(db)], [2])
        self.assertEqual(service.report_found(db, "鑰匙", "教室")["data"]["id"], 3)

    def test_upgrades_existing_rows_without_guessing_dates(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("""
                CREATE TABLE categories (name TEXT PRIMARY KEY);
                INSERT INTO categories VALUES ('雨傘');
                CREATE TABLE items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, category TEXT NOT NULL,
                    location TEXT NOT NULL, description TEXT,
                    status TEXT NOT NULL DEFAULT '待認領', claimer TEXT
                );
                INSERT INTO items VALUES (14, '雨傘', '宿舍', '黃色', '已認領', 'T3');
                INSERT INTO items VALUES (15, '錢包', '操場', NULL, '待認領', NULL);
            """)
        repo.init_db(self.db)
        repo.init_db(self.db)
        old = repo.get_item(self.db, 14)
        self.assertEqual(
            (old["claimer"], old["description"], old["status"]), ("T3", "黃色", "已認領")
        )
        self.assertIsNone(old["registered_at"])
        self.assertIsNone(old["claimed_at"])
        self.assertIn("—", service.search(self.db)["message"])
        self.assertEqual(len(repo.category_stats(self.db)), len(CATEGORIES))
        self.assertTrue(service.claim(self.db, 15, "T3")["ok"])
        self.assertTrue(repo.get_item(self.db, 15)["claimed_at"])
        self.assertEqual(repo.add_item(self.db, "雨傘", "宿舍", ""), 16)
        self.assertFalse(service.claim(self.db, 16, "T3")["ok"])

    def test_incompatible_table_is_left_intact(self):
        with closing(sqlite3.connect(self.db)) as conn:
            conn.executescript("CREATE TABLE items (name TEXT); INSERT INTO items VALUES ('原始');")
        with self.assertRaisesRegex(sqlite3.DatabaseError, "不相容"):
            repo.init_db(self.db)
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT * FROM items").fetchall(), [("原始",)])
            self.assertFalse(
                conn.execute("SELECT 1 FROM sqlite_master WHERE name='categories'").fetchone()
            )


class InventoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "items.sqlite3"
        repo.init_db(self.db)

    def add(self, category="雨傘", location="圖書館", description=""):
        result = service.report_found(self.db, category, location, description)
        self.assertTrue(result["ok"], result["message"])
        return result["data"]["id"]

    def test_every_category_can_be_registered_and_found(self):
        for category in CATEGORIES:
            with self.subTest(category=category):
                item_id = self.add(category)
                self.assertEqual(
                    service.search(self.db, category)["data"]["items"][0]["id"], item_id
                )

    def test_every_location_can_be_registered_and_found(self):
        for location in LOCATIONS:
            with self.subTest(location=location):
                item_id = self.add(location=location)
                results = service.search(self.db, location=location)
                self.assertEqual(results["data"]["items"][0]["id"], item_id)

    def test_rejects_unknown_or_missing_choices_without_writing(self):
        for pair in (("飛機", "宿舍"), ("眼鏡", "車站"), (None, "餐廳"), ("雨傘", None)):
            with self.subTest(pair=pair):
                self.assertFalse(service.report_found(self.db, *pair)["ok"])
        self.assertFalse(service.search(self.db, "飛機")["ok"])
        self.assertFalse(service.search(self.db, location="車站")["ok"])
        self.assertEqual(repo.find_items(self.db), [])

    def test_description_limit_counts_characters(self):
        description = "藍" * MAX_DESCRIPTION
        self.add(description=description)
        for invalid in (description + "色", 9, None):
            self.assertFalse(service.report_found(self.db, "雨傘", "圖書館", invalid)["ok"])
        self.assertEqual([item["description"] for item in repo.find_items(self.db)], [description])

    def test_text_is_stored_literally(self):
        text = "O'Brien 的折傘"
        self.add(description=f" {text} ")
        self.assertIn(text, service.search(self.db)["message"])
        self.assertEqual(repo.get_item(self.db, 1)["description"], text)

    def test_search_combines_filters_and_omits_returned_items(self):
        self.add("眼鏡", "宿舍")
        self.add("錢包", "宿舍")
        self.add("眼鏡", "停車場")
        self.add("眼鏡", "宿舍")
        self.assertTrue(service.claim(self.db, 4, "R11")["ok"])
        items = service.search(self.db)["data"]["items"]
        self.assertEqual([item["id"] for item in items], [3, 2, 1])
        self.assertNotIn("claimer", items[0])
        self.assertEqual(service.search(self.db, "眼鏡", "宿舍")["data"]["items"], [items[-1]])
        self.assertEqual(service.search(self.db, "水壺")["data"]["items"], [])

    def test_invalid_ids_and_unknown_items_do_not_change_records(self):
        self.add()
        for item_id in (None, 0, -5, "1", True, 1.0, 99, MAX_ITEM_ID + 1):
            with self.subTest(item_id=item_id):
                self.assertFalse(service.claim(self.db, item_id, "N8")["ok"])
        self.assertEqual(repo.get_item(self.db, 1)["status"], "待認領")
        self.assertIsNone(repo.get_item(self.db, 99))

    def test_invalid_name_never_claims(self):
        self.add()
        for name in ("", "  ", None, 23, "A\nB", "X" * (MAX_NAME + 1)):
            with self.subTest(name=name):
                self.assertFalse(service.claim(self.db, 1, name)["ok"])
        self.assertTrue(service.claim(self.db, 1, "X" * MAX_NAME)["ok"])

    def test_claim_cannot_be_overwritten(self):
        self.add()
        self.assertTrue(service.claim(self.db, 1, " R2 ")["ok"])
        self.assertFalse(service.claim(self.db, 1, "R3")["ok"])
        self.assertEqual(repo.get_item(self.db, 1)["claimer"], "R2")
        self.assertEqual(repo.find_items(self.db), [])

    def test_limit_applies_to_each_trimmed_name(self):
        for _ in range(3):
            self.add()
        self.assertTrue(service.claim(self.db, 1, "R2")["ok"])
        self.assertTrue(service.claim(self.db, 2, " R2 ")["ok"])
        self.assertFalse(service.claim(self.db, 3, "R2")["ok"])
        self.assertTrue(service.claim(self.db, 3, "R3")["ok"])

    def test_stats_include_zero_counts_and_separate_statuses(self):
        self.add()
        self.add()
        self.add("水壺")
        service.claim(self.db, 1, "R4")
        rows = service.stats(self.db)["data"]["rows"]
        self.assertEqual([row["類別"] for row in rows], list(CATEGORIES))
        self.assertEqual(rows[0], {"類別": "雨傘", "總件數": 2, "待認領": 1, "已認領": 1})
        self.assertEqual(rows[1]["待認領"], 1)
        self.assertEqual(sum(row["總件數"] for row in rows[2:]), 0)

    def compete(self, requests):
        barrier = Barrier(len(requests), timeout=10)

        def run(args):
            barrier.wait()
            return service.claim(self.db, *args)["ok"]

        with ThreadPoolExecutor(max_workers=len(requests)) as workers:
            results = list(workers.map(run, requests))
        self.assertEqual(sum(results), 1)

    def test_simultaneous_claims_choose_one_recipient(self):
        self.add()
        self.compete([(1, "R1"), (1, "R2")])
        self.assertIn(repo.get_item(self.db, 1)["claimer"], {"R1", "R2"})

    def test_simultaneous_claims_respect_last_available_slot(self):
        for _ in range(3):
            self.add()
        service.claim(self.db, 1, "R1")
        self.compete([(2, "R1"), (3, "R1")])
        self.assertEqual(len(repo.find_items(self.db)), 1)
        self.assertEqual(repo.category_stats(self.db)[0]["已認領"], 2)
