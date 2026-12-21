"""Concurrent confirmation and process-equivalent app restart, with direct SQLite checks."""

import argparse
import json
import sqlite3
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

from app.settings import COOKIE, ROOT
from scripts.harness import server_client


def trial(path: Path, shared_key: bool, workers: int) -> dict:
    with server_client(path) as client, closing(sqlite3.connect(path)) as db:
        client.post("/login", json={"account": "u1"}).raise_for_status()
        token = client.cookies[COOKIE]
        initial = (
            client.post("/ask", json={"message": "Ｄ７３１の交換をお願いいたします。"})
            .raise_for_status()
            .json()
        )
        draft = initial["draft"]["id"]
        endpoint = f"/tickets/{draft}/confirm"
        assert initial["action"] == "draft"
        before = db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        assert before == 0
        barrier = threading.Barrier(workers)

        def submit(i):
            request_id = "same-key" if shared_key else f"retry-{i}"
            barrier.wait(timeout=15)
            start = perf_counter()
            result = (
                client.post(endpoint, json={"request_id": request_id}).raise_for_status().json()
            )
            return {
                "request_id": request_id,
                "trace_id": result["trace_id"],
                "ticket_id": result["ticket_id"],
                "replayed": result["replayed"],
                "latency_ms": round((perf_counter() - start) * 1000, 3),
            }

        with ThreadPoolExecutor(max_workers=workers) as pool:
            responses = list(pool.map(submit, range(workers)))
        rows = db.execute("SELECT id,status FROM tickets").fetchall()
        assert len(rows) == 1 and rows[0][1] == "pending_review"
        assert {r["ticket_id"] for r in responses} == {rows[0][0]}
        assert sum(r["replayed"] for r in responses) == workers - 1
        assert len(set(r["trace_id"] for r in responses)) == workers
        assert db.execute("SELECT state FROM drafts").fetchall() == [("confirmed",)]
        attempts = db.execute(
            "SELECT COUNT(*) FROM audit WHERE operation='create_ticket'"
        ).fetchone()[0]
        assert attempts == workers
    # Shutdown Uvicorn, dispose the pool, reopen the file with a fresh app and HTTP client.
    with server_client(path) as restarted, closing(sqlite3.connect(path)) as db:
        restarted.cookies.set(COOKIE, token)
        replay = (
            restarted.post(endpoint, json={"request_id": responses[0]["request_id"]})
            .raise_for_status()
            .json()
        )
        assert replay["ticket_id"] == rows[0][0] and replay["replayed"]
        chat = (
            restarted.get("/conversations/" + initial["conversation_id"]).raise_for_status().json()
        )
        assert len(chat["turns"]) == 2 and chat["turns"][-1]["ticket"]["id"] == rows[0][0]
        after = db.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = db.execute("PRAGMA foreign_key_check").fetchall()
        assert after == 1 and integrity == "ok" and not foreign_keys
        return {
            "workers": workers,
            "shared_request_id": shared_key,
            "draft_id": draft,
            "tickets_before": before,
            "tickets_after": len(rows),
            "ticket_status": rows[0][1],
            "attempts_before_restart": attempts,
            "responses": responses,
            "restart_replay_id": replay["ticket_id"],
            "tickets_after_restart": after,
            "turns_after_restart": len(chat["turns"]),
            "integrity": integrity,
            "foreign_key_errors": len(foreign_keys),
        }


def verify(out: Path, workers: int = 12):
    rows = []
    with tempfile.TemporaryDirectory(prefix="koto-race-") as folder:
        for shared in (True, False):
            row = trial(Path(folder) / f"concurrent-{int(shared)}.sqlite3", shared, workers)
            print(
                f"{workers} concurrent, shared={shared}, id={row['restart_replay_id']}, rows={row['tickets_after_restart']}, integrity={row['integrity']}"
            )
            rows.append(row)
    out.mkdir(exist_ok=True, parents=True)
    (out / "concurrency.json").write_text(
        json.dumps(
            {
                "utc": datetime.now(UTC).isoformat(),
                "runs": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "local")
    parser.add_argument("--workers", type=int, choices=range(2, 33), default=12)
    args = parser.parse_args()
    verify(args.out, args.workers)
