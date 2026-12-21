"""Verify SQLite recovery after two abrupt exits of isolated HTTP server processes.

Only the three short-lived children below can be interrupted. Each is given a
new temporary database, never the workbench database or the user's environment.
"""

import argparse
import json
import multiprocessing
import os
import sqlite3
import tempfile
from contextlib import closing, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

import httpx
from sqlalchemy import event

from app.main import create_app
from app.settings import COOKIE, ROOT, Settings
from scripts.harness import running_server

BEFORE_COMMIT = 31
AFTER_RESPONSE = 32


def _worker(path, channel, interrupt_insert):
    app = create_app(Settings(db=path, demo=False))
    if interrupt_insert:
        # A test-only SQLAlchemy hook. No operation or parameter on the public server exposes it.
        @event.listens_for(app.state.database.engine, "after_cursor_execute")
        def after_insert(conn, _cursor, statement, _params, _ctx, _many):
            if statement.upper().startswith("INSERT INTO TICKETS "):
                assert conn.in_transaction()
                os._exit(BEFORE_COMMIT)

    with running_server(app) as host:
        channel.send(host)
        if channel.recv() == "interrupt":
            os._exit(AFTER_RESPONSE)


@contextmanager
def worker(path: Path, interrupt_insert=False):
    ctx = multiprocessing.get_context("spawn")
    control, channel = ctx.Pipe()
    child = ctx.Process(target=_worker, args=(path, channel, interrupt_insert))
    child.start()
    channel.close()
    try:
        if not control.poll(25):
            raise TimeoutError("temporary HTTP server did not start")
        host = control.recv()
        with httpx.Client(base_url=host, trust_env=False, timeout=12) as client:
            yield client, child, control
    finally:
        if child.is_alive():
            with suppress(BrokenPipeError, EOFError, OSError):
                control.send("stop")
        control.close()
        child.join(timeout=12)
        if child.is_alive():
            child.terminate()
            child.join(timeout=5)
            raise TimeoutError("temporary HTTP server did not stop")


def snapshot(path: Path) -> dict:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        result = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("tickets", "confirmation_receipts", "turns")
        }
        result["draft_states"] = [r[0] for r in db.execute("SELECT state FROM drafts")]
        result["ticket_ids"] = [r[0] for r in db.execute("SELECT id FROM tickets")]
        result["integrity"] = db.execute("PRAGMA integrity_check").fetchone()[0]
        result["foreign_key_errors"] = len(db.execute("PRAGMA foreign_key_check").fetchall())
        assert result["integrity"] == "ok" and result["foreign_key_errors"] == 0
        return result


def exercise(path: Path) -> dict:
    body = {"request_id": "restart-demo"}
    with worker(path, interrupt_insert=True) as (c, first, _):
        c.post("/login", json={"account": "u1"}).raise_for_status()
        token = c.cookies[COOKIE]
        question = c.post("/ask", json={"message": "Ｅ０４が出ました。"}).raise_for_status().json()
        assert question["action"] == "clarify"
        pending = c.post("/ask", json={"message": "D731 换货"}).raise_for_status().json()
        endpoint = f"/tickets/{pending['draft']['id']}/confirm"
        try:
            c.post(endpoint, json=body)
        except httpx.TransportError as exc:
            interruption = type(exc).__name__
        else:
            raise AssertionError("Server returned a response despite interruption")
        first.join(timeout=10)
        assert first.exitcode == BEFORE_COMMIT
    rolled_back = snapshot(path)
    assert rolled_back["tickets"] == rolled_back["confirmation_receipts"] == 0
    assert rolled_back["draft_states"] == ["pending"] and rolled_back["turns"] == 2

    with worker(path) as (c, second, control):
        c.cookies.set(COOKIE, token)
        assert c.get("/session").raise_for_status().json()["account"] == "u1"
        followup = {"message": "K46", "conversation_id": question["conversation_id"]}
        answer = c.post("/ask", json=followup).raise_for_status().json()
        assert answer["source_ids"] == ["B2"] and answer["context"]["lang"] == "ja"
        ticket = c.post(endpoint, json=body).raise_for_status().json()
        assert not ticket["replayed"] and ticket["ticket"]["status"] == "pending_review"
        control.send("interrupt")
        second.join(timeout=10)
        assert second.exitcode == AFTER_RESPONSE
    committed = snapshot(path)
    assert committed["draft_states"] == ["confirmed"]
    assert committed["ticket_ids"] == [ticket["ticket_id"]]
    assert committed["confirmation_receipts"] == 1 and committed["turns"] == 4

    with worker(path) as (c, third, _):
        c.cookies.set(COOKIE, token)
        replay = c.post(endpoint, json=body).raise_for_status().json()
        assert replay["replayed"] and replay["ticket_id"] == ticket["ticket_id"]
        history = c.get("/conversations/" + pending["conversation_id"]).raise_for_status().json()
        assert len(history["turns"]) == 2 and history["turns"][-1]["ticket"] == ticket["ticket"]
    assert third.exitcode == 0
    final = snapshot(path)
    assert final == committed
    return {
        "utc": datetime.now(UTC).isoformat(),
        "db": "isolated SQLite WAL",
        "child_process_ids": [p.pid for p in (first, second, third)],
        "child_exit_codes": [p.exitcode for p in (first, second, third)],
        "interrupted_http": interruption,
        "after_uncommitted_exit": rolled_back,
        "continued_sources": answer["source_ids"],
        "continued_language": answer["context"]["lang"],
        "after_acknowledged_exit": committed,
        "after_replay": final,
        "replayed_ticket_id": replay["ticket_id"],
        "replayed": replay["replayed"],
    }


def verify(out: Path):
    if not __debug__:
        raise SystemExit("Run without -O so recovery assertions are enabled.")
    with tempfile.TemporaryDirectory(prefix="koto-restart-") as folder:
        record = exercise(Path(folder) / "recovery.sqlite3")
    out.mkdir(parents=True, exist_ok=True)
    (out / "recovery.json").write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("Recovery PASS", record["child_exit_codes"], record["replayed_ticket_id"])
    for name in ("after_uncommitted_exit", "after_acknowledged_exit", "after_replay"):
        print(name, record[name])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "reports" / "local")
    verify(parser.parse_args().out)
