"""Shared values for registration, search and message parsing."""

ACTIONS = ("登記", "查詢", "認領")
CATEGORIES = ("雨傘", "水壺", "學生證", "耳機", "鑰匙", "眼鏡", "錢包", "其他")
LOCATIONS = ("圖書館", "餐廳", "體育館", "教室", "操場", "宿舍", "停車場")
MAX_CLAIMS_PER_PERSON = 2
MAX_DESCRIPTION = 50
MAX_NAME = 64
MAX_ITEM_ID = 2**63 - 1
