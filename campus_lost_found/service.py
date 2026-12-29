"""Registration, search and claim rules shared by the command line and web desk."""

from datetime import UTC, datetime

from . import parser, repository
from .config import (
    CATEGORIES,
    LOCATIONS,
    MAX_CLAIMS_PER_PERSON,
    MAX_DESCRIPTION,
    MAX_ITEM_ID,
    MAX_NAME,
)


def _result(ok, message, data=None):
    return {"ok": ok, "message": message, "data": data}


def local_date(utc_value):
    """Display SQLite UTC timestamps in the operator's local time."""
    if not utc_value:
        return "—"
    return datetime.fromisoformat(utc_value).replace(tzinfo=UTC).astimezone().strftime("%Y-%m-%d")


def report_found(db_path, category, location, description=""):
    if category not in CATEGORIES:
        return _result(False, "請選擇物品類別。")
    if location not in LOCATIONS:
        return _result(False, "請選擇拾獲地點。")
    if not isinstance(description, str) or len(description) > MAX_DESCRIPTION:
        return _result(False, f"物品描述不可超過 {MAX_DESCRIPTION} 字。")
    item_id = repository.add_item(db_path, category, location, description.strip())
    return _result(True, f"已登記 #{item_id}　{location} · {category}", {"id": item_id})


def search(db_path, category=None, location=None):
    """List all pending items when no filters are supplied."""
    if category is not None and category not in CATEGORIES:
        return _result(False, "無此物品類別。")
    if location is not None and location not in LOCATIONS:
        return _result(False, "無此拾獲地點。")
    items = repository.find_items(db_path, category, location)
    if not items:
        return _result(True, "目前沒有符合的待認領物品。", {"items": []})
    lines = [
        f"#{item['id']}　{item['category']} · {item['location']} · {local_date(item['registered_at'])}"
        + (f"　{item['description']}" if item["description"] else "")
        for item in items
    ]
    return _result(True, "\n".join(lines), {"items": items})


def claim(db_path, item_id, claimer):
    if type(item_id) is not int or not 0 < item_id <= MAX_ITEM_ID:
        return _result(False, "請提供一個有效的物品編號。")
    if not isinstance(claimer, str) or not claimer.strip():
        return _result(False, "請填寫認領人姓名或代號。")
    claimer = claimer.strip()
    if len(claimer) > MAX_NAME or not claimer.isprintable():
        return _result(False, f"姓名或代號限 {MAX_NAME} 字，請勿換行。")
    status, category = repository.claim_item(db_path, item_id, claimer, MAX_CLAIMS_PER_PERSON)
    if status == "missing":
        return _result(False, f"找不到編號 #{item_id} 的物品。")
    if status == "claimed":
        return _result(False, f"編號 #{item_id} 已經被認領。")
    if status == "limit":
        return _result(False, f"此認領人已達 {MAX_CLAIMS_PER_PERSON} 件上限。")
    return _result(True, f"已完成認領 #{item_id}　{category}", {"id": item_id})


def stats(db_path):
    rows = repository.category_stats(db_path)
    return _result(True, "各類別統計", {"rows": rows})


def handle_message(db_path, user_text, claimer="", ask_fn=parser.keyword_reply):
    if not isinstance(user_text, str) or not user_text.strip():
        return _result(False, "請輸入訊息。")
    parsed = parser.parse_message(user_text, ask_fn)
    category = None if parsed["category"] == parser.UNKNOWN else parsed["category"]
    location = None if parsed["location"] == parser.UNKNOWN else parsed["location"]
    if parsed["action"] == "查詢":
        if not category and not location:
            return _result(False, "請說明要找什麼物品，或在哪裡遺失的。")
        return search(db_path, category, location)
    # An external parser can suggest search terms, but cannot invent a write or change its target.
    local = parser.parse_message(user_text)
    if parsed != local:
        return _result(False, "無法核對訊息內容。請用明確的登記或認領指令。")
    if parsed["action"] == "登記":
        return report_found(db_path, category, location, user_text)
    if parsed["action"] == "認領":
        return claim(db_path, parsed["item_id"], claimer)
    return _result(False, "無法判斷需求。請說明要登記、查詢或認領的物品。")
