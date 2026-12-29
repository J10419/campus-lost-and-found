"""Console entry point for the lost-and-found desk."""

import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from . import parser, repository, service
from .config import CATEGORIES, LOCATIONS


def default_database():
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
    else:
        root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "campus-lost-and-found" / "items.sqlite3"


def arguments():
    app = argparse.ArgumentParser(prog="campus-lost-found", description="校園失物招領")
    app.add_argument(
        "--db", type=Path, default=default_database(), help="SQLite 檔案，預設 %(default)s"
    )
    app.add_argument("--json", action="store_true", help="以 JSON 輸出指令結果")
    commands = app.add_subparsers(dest="command", required=True)

    report = commands.add_parser("report", help="登記拾獲物品")
    report.add_argument("category", choices=CATEGORIES)
    report.add_argument("location", choices=LOCATIONS)
    report.add_argument("--description", "-d", default="", help="顏色、款式等辨識特徵")

    search = commands.add_parser("search", help="列出或篩選待認領物品")
    search.add_argument("--category", "-c", choices=CATEGORIES)
    search.add_argument("--location", "-l", choices=LOCATIONS)

    claim = commands.add_parser("claim", help="確認身分後記錄認領")
    claim.add_argument("item_id", type=int, help="物品編號")
    claim.add_argument("--name", "-n", required=True, help="認領人姓名或代號")

    commands.add_parser("stats", help="依類別統計物品件數")
    message = commands.add_parser("message", help="以中文語句登記、查詢或認領")
    message.add_argument("text")
    message.add_argument("--name", "-n", default="", help="認領時必填")
    message.add_argument("--groq-model", help="改用 Groq 解析，會將訊息送至外部服務")

    web = commands.add_parser("web", help="開啟本機網頁介面")
    web.add_argument("--port", type=int, default=7860)
    return app


def _message(args):
    if not args.groq_model:
        return service.handle_message(args.db, args.text, args.name)
    try:
        from groq import Groq, GroqError
    except ImportError as exc:
        raise RuntimeError('請先安裝 Groq 擴充套件：python -m pip install ".[groq]"') from exc
    if not os.environ.get("GROQ_API_KEY"):
        raise RuntimeError("使用 Groq 前，請設定 GROQ_API_KEY。")
    try:
        with Groq(timeout=15, max_retries=2) as client:
            ask = parser.make_groq_ask(client, args.groq_model)
            return service.handle_message(args.db, args.text, args.name, ask)
    except GroqError as exc:
        raise RuntimeError("Groq 無法解析訊息，請確認模型名稱、金鑰或網路連線。") from exc


def _run(args):
    if args.command == "report":
        return service.report_found(args.db, args.category, args.location, args.description)
    if args.command == "search":
        return service.search(args.db, args.category, args.location)
    if args.command == "claim":
        return service.claim(args.db, args.item_id, args.name)
    if args.command == "message":
        return _message(args)
    return service.stats(args.db)


def main(argv=None):
    # Windows can use a legacy code page for pipes even when its console is Unicode.
    if os.name == "nt" and not os.environ.get("PYTHONIOENCODING"):
        for stream in (sys.stdout, sys.stderr):
            if not stream.isatty() and hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8")
    app = arguments()
    args = app.parse_args(argv)
    if args.command == "web" and (args.json or not 1 <= args.port <= 65535):
        app.error("web 使用 1 到 65535 之間的連接埠，且不支援 --json。")
    try:
        args.db = args.db.expanduser().resolve()
        repository.init_db(args.db)
        if args.command == "web":
            from .ui import launch

            launch(args.db, args.port)
            return 0
        result = _run(args)
    except (OSError, sqlite3.Error, RuntimeError) as exc:
        result = {"ok": False, "message": str(exc), "data": None}
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif not result["ok"]:
        print(result["message"], file=sys.stderr)
    elif args.command == "stats":
        print("類別\t總件數\t待認領\t已認領")
        for row in result["data"]["rows"]:
            print(row["類別"], row["總件數"], row["待認領"], row["已認領"], sep="\t")
    else:
        print(result["message"])
    return 0 if result["ok"] else 1
