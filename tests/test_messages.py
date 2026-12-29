"""Deterministic message handling; these tests never contact a model."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock

from campus_lost_found import parser, repository, service
from campus_lost_found.config import CATEGORIES, LOCATIONS, MAX_ITEM_ID


class ParserTests(unittest.TestCase):
    def test_accepted_vocabulary(self):
        for category in CATEGORIES:
            for location in LOCATIONS:
                with self.subTest(category=category, location=location):
                    result = parser.parse_message(f"我在{location}撿到{category}")
                    self.assertEqual(result["action"], "登記")
                    self.assertEqual(result["category"], category)
                    self.assertEqual(result["location"], location)

    def test_malformed_responses_cannot_select_a_command(self):
        for reply in ("", None, "登記|錢包", "認領|雨傘|教室|3", "刪除|雨傘|教室"):
            with self.subTest(reply=reply):
                result = parser.parse_reply(reply, "文字")
                self.assertEqual(result["action"], parser.UNKNOWN)

    def test_fields_are_checked_independently(self):
        result = parser.parse_reply(" 查詢 | 船 | 宿舍 ", "找東西")
        self.assertEqual(result["category"], parser.UNKNOWN)
        self.assertEqual(result["location"], "宿舍")
        self.assertEqual(result["action"], "查詢")

    def test_single_positive_item_id_must_come_from_the_user(self):
        for text in (
            "認領",
            "認領 0",
            "認領 -1",
            "認領 1 和 2",
            "認領 3.5",
            f"認領 {MAX_ITEM_ID + 1}",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parser.parse_reply("認領|未知|未知", text)["item_id"])
        self.assertEqual(parser.parse_message("我要認領 １２ 號")["item_id"], 12)

    def test_groq_adapter_passes_prompt_and_only_the_supplied_message(self):
        create = Mock()
        client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
        ask = parser.make_groq_ask(client, "sample-model")
        message = SimpleNamespace(content="查詢|水壺|操場")
        create.return_value = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        self.assertEqual(ask("在操場掉水壺"), message.content)
        params = create.call_args.kwargs
        self.assertEqual(params["model"], "sample-model")
        self.assertEqual(params["messages"][-1], {"role": "user", "content": "在操場掉水壺"})
        self.assertEqual(params["messages"][0]["role"], "system")
        create.return_value = SimpleNamespace(choices=[])
        self.assertEqual(ask("在操場掉水壺"), "")


class MessageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "desk.sqlite3"
        repository.init_db(self.db)

    def test_registration_search_and_claim(self):
        registration = "我在餐廳撿到不鏽鋼水壺"
        result = service.handle_message(self.db, registration)
        self.assertTrue(result["ok"])
        search = service.handle_message(self.db, "有人撿到我的水壺嗎？")
        self.assertEqual([item["description"] for item in search["data"]["items"]], [registration])
        self.assertTrue(service.handle_message(self.db, "我要認領 1 號", "R2")["ok"])
        self.assertEqual(repository.find_items(self.db), [])

    def test_search_by_location_only(self):
        service.report_found(self.db, "眼鏡", "宿舍")
        service.report_found(self.db, "眼鏡", "餐廳")
        result = service.handle_message(self.db, "我在宿舍掉了東西")
        self.assertEqual([row["id"] for row in result["data"]["items"]], [1])

    def test_blank_message_never_calls_external_parser(self):
        ask = Mock()
        for text in (None, "", "  "):
            self.assertFalse(service.handle_message(self.db, text, ask_fn=ask)["ok"])
        ask.assert_not_called()

    def test_ambiguous_or_negative_messages_do_not_register_items(self):
        for text in (
            "什麼",
            "我要查詢",
            "我撿到雨傘",
            "我在宿舍撿到眼鏡和錢包",
            "我沒有在教室撿到錢包",
            "你在教室撿到雨傘嗎？",
            "不要登記宿舍的錢包",
        ):
            with self.subTest(text=text):
                self.assertFalse(service.handle_message(self.db, text)["ok"])
        self.assertEqual(repository.find_items(self.db), [])

    def test_questions_and_ambiguous_claims_leave_item_available(self):
        service.report_found(self.db, "雨傘", "教室")
        for text in (
            "認領1號了嗎？",
            "不要認領 1",
            "認領 1 和 2",
            "能認領 1 號嗎",
            "認領 -1",
            "取消認領 1 號",
            "認領 1.0",
            "認領 1 號還是 2 號",
        ):
            with self.subTest(text=text):
                self.assertFalse(service.handle_message(self.db, text, "R3")["ok"])
        self.assertFalse(service.handle_message(self.db, "認領1號")["ok"])
        self.assertTrue(service.handle_message(self.db, "認領 #1", "R3")["ok"])

    def test_injected_parser_can_register_when_the_message_matches(self):
        ask = Mock(return_value="登記|學生證|餐廳")
        text = "我在餐廳撿到一張學生證"
        self.assertTrue(service.handle_message(self.db, text, ask_fn=ask)["ok"])
        ask.assert_called_once_with(text)
        self.assertEqual(repository.get_item(self.db, 1)["description"], text)

    def test_external_reply_cannot_invent_or_redirect_a_write(self):
        service.report_found(self.db, "眼鏡", "宿舍")
        for text, reply in (
            ("請幫我找編號 1", "認領|未知|未知"),
            ("有人撿到我的眼鏡嗎？", "登記|眼鏡|宿舍"),
            ("我在宿舍撿到錢包", "登記|眼鏡|宿舍"),
            ("不要認領 1", "認領|未知|未知"),
            ("認領 1", ""),
        ):
            with self.subTest(text=text):
                result = service.handle_message(self.db, text, "Z", Mock(return_value=reply))
                self.assertFalse(result["ok"])
        self.assertEqual([row["id"] for row in repository.find_items(self.db)], [1])

    def test_external_parser_can_resolve_a_search_synonym(self):
        service.report_found(self.db, "眼鏡", "宿舍")
        result = service.handle_message(
            self.db, "有看到我的鏡架嗎？", ask_fn=Mock(return_value="查詢|眼鏡|未知")
        )
        self.assertEqual(result["data"]["items"][0]["id"], 1)
