"""Traditional Chinese intent parsing with an optional model adapter."""

import re

from .config import ACTIONS, CATEGORIES, LOCATIONS, MAX_ITEM_ID

UNKNOWN = "未知"
PROMPT = f"""將失物招領訊息分成三個欄位。只回覆一行「動作|類別|地點」。
動作限於{"、".join(ACTIONS)}，拾獲物品是登記，找失物是查詢。
類別限於{"、".join(CATEGORIES)}。
地點限於{"、".join(LOCATIONS)}。
不明確的欄位寫「未知」。"""


def _unique(text, choices):
    matches = [word for word in choices if word in text]
    return matches[0] if len(matches) == 1 else UNKNOWN


def keyword_reply(text):
    """Require an affirmative instruction for writes, never a question about an item."""
    text = text.strip()
    if any(
        term in text
        for term in ("有人撿到", "有人拾獲", "查詢", "掉了", "找", "遺失", "不見", "待認領")
    ):
        action = "查詢"
    elif re.fullmatch(
        r"(?:我(?:要|想|想要)?|請(?:幫我)?)?認領\s*(?:編號|#|第)?\s*\d+\s*號?[。！!]?", text
    ):
        action = "認領"
    elif any(term in text for term in ("撿到", "拾獲", "登記")) and not any(
        term in text
        for term in (
            "不想",
            "不要",
            "沒有",
            "沒撿",
            "未撿",
            "取消",
            "別登記",
            "不登記",
            "嗎",
            "是否",
            "？",
            "?",
            "認領",
        )
    ):
        action = "登記"
    elif "掉" in text:
        action = "查詢"
    else:
        action = UNKNOWN
    return f"{action}|{_unique(text, CATEGORIES)}|{_unique(text, LOCATIONS)}"


def parse_reply(reply, user_text):
    """Trust only exact field values. An item ID must come from the original message."""
    parts = [value.strip() for value in reply.split("|")] if isinstance(reply, str) else []
    if len(parts) != 3:
        parts = [UNKNOWN] * 3
    action, category, location = parts
    numbers = re.findall(r"[+-]?\d+", user_text)
    item_id = None
    if len(numbers) == 1 and numbers[0].isdecimal() and len(numbers[0]) <= 19:
        value = int(numbers[0])
        if 0 < value <= MAX_ITEM_ID:
            item_id = value
    return {
        "action": action if action in ACTIONS else UNKNOWN,
        "category": category if category in CATEGORIES else UNKNOWN,
        "location": location if location in LOCATIONS else UNKNOWN,
        "item_id": item_id,
    }


def parse_message(user_text, ask_fn=keyword_reply):
    return parse_reply(ask_fn(user_text), user_text)


def make_groq_ask(client, model):
    """Use a caller-provided Groq client. Retry and timeout settings belong to the client."""

    def ask(text):
        response = client.chat.completions.create(
            model=model,
            messages=[{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
        )
        return response.choices[0].message.content if response.choices else ""

    return ask
