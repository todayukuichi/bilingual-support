"""Read-only inspection for the demo operator. Never print tokens or customer messages."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from app.settings import ACCOUNTS, Settings


def inspect(path: Path, owner: str) -> dict:
    if owner not in ACCOUNTS:
        raise ValueError("invalid account")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        return {
            "account": owner,
            "counts": {
                name: db.execute(f"SELECT COUNT(*) FROM {name} WHERE owner=?", (owner,)).fetchone()[
                    0
                ]
                for name in ("conversations", "turns", "drafts", "tickets")
            },
            "drafts": [
                dict(r)
                for r in db.execute(
                    "SELECT id, order_id, model, state FROM drafts WHERE owner=? ORDER BY created_at DESC LIMIT 10",
                    (owner,),
                )
            ],
            "tickets": [
                dict(r)
                for r in db.execute(
                    "SELECT id, order_id, draft_id, request_id, status FROM tickets WHERE owner=? ORDER BY created_at DESC LIMIT 10",
                    (owner,),
                )
            ],
            "confirmation_attempts": [
                dict(r)
                for r in db.execute(
                    "SELECT trace_id, request_id, outcome, elapsed_ms, error FROM audit WHERE owner=? AND operation='confirm' ORDER BY seq DESC LIMIT 10",
                    (owner,),
                )
            ],
            "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Console inspection of one demo account in an existing SQLite file."
    )
    parser.add_argument("--account", choices=ACCOUNTS, required=True)
    parser.add_argument("--db", type=Path, default=Settings.load().db_path)
    args = parser.parse_args()
    if not args.db.is_file():
        parser.error("数据库尚未创建，请先启动 KotoDesk。")
    print(json.dumps(inspect(args.db, args.account), ensure_ascii=False, indent=2))
