"""Local Gradio desk for registering and returning items."""

import os
from html import escape
from pathlib import Path

from . import service
from .config import CATEGORIES, LOCATIONS, MAX_CLAIMS_PER_PERSON, MAX_DESCRIPTION, MAX_NAME

ALL_CATEGORIES = "所有類別"
ALL_LOCATIONS = "所有地點"
HEADER = """
<header class="desk-header">
  <svg viewBox="0 0 48 48" width="48" height="48" aria-hidden="true">
    <rect width="48" height="48" rx="14" fill="#10594e"/>
    <path d="M10 17l8-7h12l8 7v17a4 4 0 0 1-4 4H14a4 4 0 0 1-4-4z"
          fill="none" stroke="#fffcf3" stroke-width="2.5" stroke-linejoin="round"/>
    <path d="M10 23h8a6 6 0 0 0 12 0h8" stroke="#fffcf3" fill="none" stroke-width="2.5"/>
    <circle cx="24" cy="17" r="3" fill="#f6bf57"/>
  </svg>
  <div><h1>校園失物招領</h1><div class="wordmark">CAMPUS LOST &amp; FOUND</div></div>
</header>
"""


def _summary(rows):
    total, pending, returned = (
        sum(row[key] for row in rows) for key in ("總件數", "待認領", "已認領")
    )
    return (
        '<div class="summary">'
        f"<div><span>累計登記</span><strong>{total}</strong></div>"
        f'<div><span class="pending">待認領</span><strong>{pending}</strong></div>'
        f'<div><span class="returned">已認領</span><strong>{returned}</strong></div></div>'
    )


def _table(headers, rows):
    if not rows:
        return '<div class="empty">目前沒有符合的待認領物品。</div>'
    headings = "".join(f'<th scope="col">{field}</th>' for field in headers)
    lines = []
    for row in rows:
        cells = "".join(f"<td>{escape(str(value))}</td>" for value in row)
        lines.append(f"<tr>{cells}</tr>")
    return (
        '<div class="scroll"><table class="inventory">'
        f"<thead><tr>{headings}</tr></thead><tbody>{''.join(lines)}</tbody></table></div>"
    )


def _snapshot(db_path, category, location):
    cat = None if category == ALL_CATEGORIES else category
    loc = None if location == ALL_LOCATIONS else location
    result = service.search(db_path, cat, loc)
    stats = service.stats(db_path)["data"]["rows"]
    items = result["data"]["items"] if result["ok"] else []
    inventory = _table(
        ("編號", "物品", "拾獲地點", "特徵", "登記日期"),
        [
            (
                f"#{item['id']}",
                item["category"],
                item["location"],
                item["description"] or "—",
                service.local_date(item["registered_at"]),
            )
            for item in items
        ],
    )
    columns = ("類別", "總件數", "待認領", "已認領")
    breakdown = _table(columns, [[row[column] for column in columns] for row in stats])
    return _summary(stats), inventory, breakdown


def _feedback(result):
    kind = "success" if result["ok"] else "error"
    return f'<div role="status" class="feedback {kind}">{escape(result["message"])}</div>'


def _gradio():
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
    try:
        import gradio as gr
    except ImportError as exc:
        raise RuntimeError('請先安裝網頁介面：python -m pip install ".[web]"') from exc
    return gr


def build_app(db_path):
    gr = _gradio()

    def refresh(category, location):
        return _snapshot(db_path, category, location)

    def register(category, location, description, filter_cat, filter_loc):
        result = service.report_found(db_path, category, location, description or "")
        return (
            _feedback(result),
            "" if result["ok"] else description,
            *refresh(filter_cat, filter_loc),
        )

    def hand_over(number, name, filter_cat, filter_loc):
        number = (number or "").strip().removeprefix("#")
        item_id = int(number) if number.isdecimal() and len(number) <= 19 else None
        result = service.claim(db_path, item_id, name)
        return (
            _feedback(result),
            "" if result["ok"] else number,
            "" if result["ok"] else name,
            *refresh(filter_cat, filter_loc),
        )

    def message(text, name, filter_cat, filter_loc):
        result = service.handle_message(db_path, text, name)
        return (
            _feedback(result),
            "" if result["ok"] else text,
            "" if result["ok"] else name,
            *refresh(filter_cat, filter_loc),
        )

    with gr.Blocks(title="校園失物招領", analytics_enabled=False, fill_width=True) as app:
        with gr.Row(elem_id="masthead", equal_height=False):
            with gr.Column(scale=4, min_width=260):
                gr.HTML(HEADER, apply_default_css=False)
            with gr.Column(scale=5, min_width=270):
                summary = gr.HTML(apply_default_css=False)
        with gr.Row(equal_height=False, elem_id="workspace"):
            with gr.Column(scale=4, min_width=322):
                with gr.Tabs():
                    with gr.Tab("拾獲登記"):
                        category = gr.Dropdown(
                            CATEGORIES, label="物品類別", value=None, filterable=False
                        )
                        location = gr.Dropdown(
                            LOCATIONS, label="拾獲地點", value=None, filterable=False
                        )
                        description = gr.Textbox(
                            label=f"辨識特徵（選填，最多 {MAX_DESCRIPTION} 字）",
                            lines=2,
                            max_length=MAX_DESCRIPTION,
                            placeholder="例如深藍色折傘、木柄。請勿填入個資。",
                        )
                        register_button = gr.Button("登記物品", variant="primary")
                        registered = gr.HTML(
                            '<div class="hint">登記後，請將物品編號貼在保管袋上。</div>',
                            apply_default_css=False,
                        )
                    with gr.Tab("辦理認領"):
                        gr.Markdown(
                            f"請先核對物品與身分。每人累計最多認領 {MAX_CLAIMS_PER_PERSON} 件。"
                        )
                        number = gr.Textbox(label="物品編號", placeholder="輸入清單內的編號")
                        name = gr.Textbox(label="認領人姓名或代號", max_length=MAX_NAME)
                        claim_button = gr.Button("確認已交還", variant="primary")
                        claimed = gr.HTML(apply_default_css=False)
                    with gr.Tab("文字輸入"):
                        gr.Markdown(
                            "輸入「我在宿舍撿到眼鏡」、「我在餐廳掉了水壺」或「認領 3 號」。"
                        )
                        text = gr.Textbox(label="訊息", lines=2, max_length=MAX_DESCRIPTION)
                        sender = gr.Textbox(
                            label="認領人姓名或代號（認領時必填）", max_length=MAX_NAME
                        )
                        send_button = gr.Button("送出訊息", variant="primary")
                        response = gr.HTML(apply_default_css=False)
            with gr.Column(scale=7, min_width=390):
                with gr.Tabs():
                    with gr.Tab("待認領清單", elem_id="pending-list"):
                        with gr.Row(elem_id="filters"):
                            filter_cat = gr.Dropdown(
                                [ALL_CATEGORIES, *CATEGORIES],
                                value=ALL_CATEGORIES,
                                label="類別",
                                filterable=False,
                                min_width=132,
                            )
                            filter_loc = gr.Dropdown(
                                [ALL_LOCATIONS, *LOCATIONS],
                                value=ALL_LOCATIONS,
                                label="地點",
                                filterable=False,
                                min_width=132,
                            )
                            reload_button = gr.Button(
                                "重新整理", min_width=98, scale=0, elem_id="refresh"
                            )
                        pending = gr.HTML(apply_default_css=False)
                    with gr.Tab("分類統計"):
                        breakdown = gr.HTML(apply_default_css=False)
        filters = [filter_cat, filter_loc]
        views = [summary, pending, breakdown]
        app.load(refresh, filters, views)
        gr.on([filter_cat.change, filter_loc.change, reload_button.click], refresh, filters, views)
        register_button.click(
            register, [category, location, description, *filters], [registered, description, *views]
        )
        claim_button.click(hand_over, [number, name, *filters], [claimed, number, name, *views])
        send_button.click(message, [text, sender, *filters], [response, text, sender, *views])
    return app


def launch(db_path, port):
    gr = _gradio()
    theme = gr.themes.Base(
        primary_hue="teal", neutral_hue="slate", font=["system-ui", "sans-serif"]
    ).set(
        body_background_fill_dark="#f5f6f2",
        body_text_color_dark="#172f2b",
        background_fill_primary_dark="#fff",
        background_fill_secondary_dark="#f1f6f3",
        block_label_text_color_dark="#36554a",
        block_title_text_color_dark="#36554a",
    )
    build_app(db_path).launch(
        server_name="127.0.0.1",
        server_port=port,
        share=False,
        enable_monitoring=False,
        footer_links=[],
        run_history=False,
        blocked_paths=[str(db_path)],
        theme=theme,
        css_paths=[Path(__file__).with_name("desk.css")],
    )
