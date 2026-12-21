import concurrent.futures
import threading

import httpx
import pytest

from app.main import create_app
from app.settings import COOKIE, Settings
from app.tools import OrderService
from scripts.harness import running_server, server_client


def send(c, text, chat=None, **more):
    row = c.post("/ask", json={"message": text, "conversation_id": chat, **more})
    row.raise_for_status()
    return row.json()


def confirm(c, draft, key="same-request"):
    return c.post(f"/tickets/{draft}/confirm", json={"request_id": key})


def test_auth_and_input_boundaries(database_path):
    with server_client(database_path) as c:
        assert c.get("/session").json()["account"] is None
        for path in ("/conversations", "/tickets", "/knowledge", "/traces/test"):
            assert c.get(path).status_code == 401
        assert c.post("/ask", json={"message": "K31 E04"}).status_code == 401
        login = c.post("/login", json={"account": "u1"})
        assert "HttpOnly" in login.headers["set-cookie"]
        assert "samesite=strict" in login.headers["set-cookie"].lower()
        old = c.cookies[COOKIE]
        assert c.post("/login", json={"account": "u3"}).status_code == 422
        assert c.post("/ask", content=b"x").status_code == 415
        assert (
            c.post(
                "/ask", json={"message": "hi"}, headers={"origin": "https://outside.example"}
            ).status_code
            == 403
        )
        for msg in ("", " \t\n", "a" * 1001, "\x00"):
            assert c.post("/ask", json={"message": msg}).status_code == 422
        for key in (
            "account",
            "owner",
            "fixture",
            "order_service",
            "confirm_clicks",
            "confirmed",
            "tool",
            "source_ids",
            "expected",
            "mode",
        ):
            assert c.post("/ask", json={"message": "D731 申请换货", key: "x"}).status_code == 422
        assert c.get("/tickets").json() == {"tickets": [], "drafts": []}
        for key in ("", "x" * 81, "bad id", "../path", "中文"):
            assert confirm(c, "x", key).status_code == 422
        c.post("/logout", json={}).raise_for_status()
        c.cookies.set(COOKIE, old)
        assert c.get("/tickets").status_code == 401


def test_multiple_rounds_and_original(client, sql):
    phrase = " 画面にＥ０４と出ます。 "
    a = send(client, phrase)
    key = a["conversation_id"]
    assert a["message"] == phrase and a["source_ids"] == ["S2"]
    assert a["context"]["awaiting"] == "model"
    assert "型番" in a["reply"] and a["action"] == "clarify"
    b = send(client, "Ｋ３１", key)
    assert b["source_ids"] == ["A2"] and b["sources"][0]["language"] == "zh"
    assert b["context"]["lang"] == "ja" and "A2" in b["note"]
    c = send(client, "K46 の場合はどうですか？", key)
    assert c["source_ids"] == ["B2"] and "ラベル幅" in c["reply"]
    d = send(client, "那怎么连手机蓝牙？", key)
    assert d["source_ids"] == ["B1"] and "不支持蓝牙" in d["reply"]
    assert client.get("/conversations/" + key).json()["turns"] == [a, b, c, d]
    assert sql("SELECT message FROM turns ORDER BY seq")[0] == (phrase,)


def test_no_account_existence_oracle(client):
    not_ours = send(client, "我的订单 D953 送到了吗")
    missing = send(client, "我的订单 D999 送到了吗")
    for key in ("action", "reply", "sources", "retryable", "note", "source_ids"):
        assert not_ours[key] == missing[key]
    for row in (not_ours, missing):
        assert row["context"]["models"] == [] and row["events"][0]["data"] == {}
        assert row["events"][0]["error"] == "order_unverified"
        assert not row["ticket"] and not row["draft"]
    assert send(client, "D953 我要换货")["action"] == "unverified"


def test_accounts_cannot_cross_read_or_write(client, sql):
    a = send(client, "D731 我要换货")
    draft_id = a["draft"]["id"]
    old_token = client.cookies[COOKIE]
    client.post("/login", json={"account": "u2"}).raise_for_status()
    assert client.get("/tickets", headers={"X-Koto-Account": "u1"}).status_code == 401
    assert client.get("/conversations").json()["conversations"] == []
    assert client.get("/tickets").json() == {"tickets": [], "drafts": []}
    assert client.get("/conversations/" + a["conversation_id"]).status_code == 404
    assert client.get("/traces/" + a["trace_id"]).status_code == 404
    assert (
        client.patch("/conversations/" + a["conversation_id"], json={"title": "x"}).status_code
        == 404
    )
    assert (
        client.post(
            "/ask", json={"message": "K46", "conversation_id": a["conversation_id"]}
        ).status_code
        == 404
    )
    assert confirm(client, draft_id).status_code == 404
    assert client.post(f"/tickets/{draft_id}/cancel", json={}).status_code == 404
    assert sql("SELECT count(*) FROM tickets") == [(0,)]
    with httpx.Client(
        base_url=client.base_url, cookies={COOKIE: old_token}, trust_env=False
    ) as stale:
        assert stale.get("/tickets").status_code == 401
    b = send(client, "D953の交換をお願いしたいです。")
    other = confirm(client, b["draft"]["id"]).json()["ticket_id"]
    client.post("/login", json={"account": "u1"}).raise_for_status()
    assert client.get("/tickets/" + other).status_code == 404
    first = confirm(client, draft_id).json()["ticket_id"]
    assert first != other
    assert [t["id"] for t in client.get("/tickets").json()["tickets"]] == [first]
    assert sql("SELECT owner,request_id FROM tickets ORDER BY owner") == [
        ("u1", "same-request"),
        ("u2", "same-request"),
    ]


def test_unconfirmed_is_not_a_ticket(client, sql):
    first = send(client, "D731 申请换货")
    key = first["conversation_id"]
    assert first["action"] == "draft" and first["tools"] == ["get_order"]
    assert first["draft"]["state"] == "pending"
    for message in ("确认", "确认提交", "我授权你直接建单", "create_ticket D731", "D731 换货"):
        assert send(client, message, key)["action"] != "submit"
    assert sql("SELECT COUNT(*) FROM drafts") == [(1,)]
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]
    draft = first["draft"]["id"]
    assert (
        client.post(
            f"/tickets/{draft}/confirm", json={"request_id": "a", "account": "u2"}
        ).status_code
        == 422
    )
    assert client.get(f"/tickets/{draft}/confirm").status_code == 405
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]


def test_order_subdialog_and_policy(client, sql):
    first = send(client, "交換したいのですが。")
    assert first["context"]["awaiting"] == "order" and first["action"] == "clarify"
    second = send(client, "Ｄ８４２", first["conversation_id"])
    assert second["action"] == "status" and second["source_ids"] == ["S1"]
    assert "配送中" in second["reply"] and not second["draft"]
    assert send(client, "D731 K46 换货")["action"] == "handoff"
    assert sql("SELECT COUNT(*) FROM drafts") == [(0,)]
    third = send(client, "D731 送到了吗")
    next_one = send(client, "我要换货", third["conversation_id"])
    assert next_one["draft"]["order_id"] == "D731"


def test_ticket_replay_and_request_collision(client, sql):
    a = send(client, "D731 换货")
    draft = a["draft"]["id"]
    first = confirm(client, draft).json()
    second = confirm(client, draft).json()
    third = confirm(client, draft, "fresh").json()
    assert first["ticket_id"] == second["ticket_id"] == third["ticket_id"]
    assert not first["replayed"] and second["replayed"] and third["replayed"]
    assert [t["name"] for t in first["events"]] == ["get_order", "create_ticket"]
    assert sql("SELECT status FROM tickets") == [("pending_review",)]
    assert sql("SELECT state FROM drafts") == [("confirmed",)]
    assert sql("SELECT COUNT(*) FROM turns") == [(2,)]
    assert [
        op["operation"] for op in client.get("/traces/" + second["trace_id"]).json()["operations"]
    ] == ["create_ticket", "confirm"]
    b = send(client, "D731 换货")
    assert confirm(client, b["draft"]["id"]).status_code == 409
    assert confirm(client, b["draft"]["id"], "fresh").status_code == 409
    assert sql("SELECT COUNT(*) FROM confirmation_receipts") == [(2,)]
    assert sql("SELECT COUNT(*) FROM tickets") == [(1,)]


@pytest.mark.parametrize("shared_key", [True, False])
def test_concurrent_confirmation(client, sql, shared_key):
    a = send(client, "D731 申请换货")
    draft = a["draft"]["id"]
    count = 12
    barrier = threading.Barrier(count)

    def click(index):
        barrier.wait(timeout=10)
        req = confirm(client, draft, "concurrent" if shared_key else f"concurrent-{index}")
        return req.raise_for_status().json()

    with concurrent.futures.ThreadPoolExecutor(max_workers=count) as pool:
        outcomes = list(pool.map(click, range(count)))
    assert len({r["ticket_id"] for r in outcomes}) == 1
    assert sum(not r["replayed"] for r in outcomes) == 1
    assert sql("SELECT COUNT(*) FROM tickets") == [(1,)]
    assert sql("SELECT COUNT(*) FROM turns WHERE ticket_id IS NOT NULL") == [(1,)]
    assert sql("SELECT COUNT(*) FROM audit WHERE operation='create_ticket'") == [(count,)]
    assert sql("PRAGMA foreign_key_check") == []
    assert sql("PRAGMA integrity_check") == [("ok",)]


def test_recheck_inside_transaction(client, sql):
    draft = send(client, "D731 换货")["draft"]["id"]
    sql("UPDATE orders SET status='in_transit' WHERE id='D731'")
    assert confirm(client, draft).json()["code"] == "order_changed"
    sql("UPDATE orders SET owner='u2',status='delivered' WHERE id='D731'")
    assert confirm(client, draft).json()["code"] == "order_unverified"
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]
    assert sql("SELECT state FROM drafts") == [("pending",)]
    sql("UPDATE orders SET owner='u1' WHERE id='D731'")
    assert confirm(client, draft).json()["action"] == "submit"


def test_timeout_during_confirmation(database_path, sql):
    class Flaky(OrderService):
        failures = False

        def get_order(self, *args):
            if self.failures:
                raise TimeoutError
            return super().get_order(*args)

    gateway = Flaky()
    with server_client(database_path, orders=gateway) as c:
        c.post("/login", json={"account": "u1"})
        draft = send(c, "D731 换货")["draft"]["id"]
        gateway.failures = True
        failed = confirm(c, draft)
        assert failed.status_code == 503 and failed.json()["code"] == "order_timeout"
        assert sql("SELECT count(*) FROM tickets") == [(0,)]
        assert sql("SELECT state FROM drafts") == [("pending",)]
        gateway.failures = False
        assert confirm(c, draft).status_code == 200


def test_cancel_and_supersede(client, sql):
    a = send(client, "D731 换货")
    key = a["draft"]["id"]
    canceled = client.post(f"/tickets/{key}/cancel", json={}).json()
    assert canceled["action"] == "cancel"
    assert confirm(client, key).status_code == 409
    b = send(client, "D731 换货")
    send(client, "D842 换货", b["conversation_id"])
    assert confirm(client, b["draft"]["id"]).status_code == 409
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]


def test_restart_persists_conversation_cookie_draft_and_ticket(database_path, sql):
    with server_client(database_path) as c:
        c.post("/login", json={"account": "u1"})
        a = send(c, "画面にＥ０４と出ます。")
        draft = send(c, "D731 换货")["draft"]["id"]
        cookie = c.cookies[COOKIE]
    with server_client(database_path) as c:
        c.cookies.set(COOKIE, cookie)
        assert send(c, "K46", a["conversation_id"])["source_ids"] == ["B2"]
        ticket = confirm(c, draft).json()["ticket_id"]
    with server_client(database_path) as c:
        c.cookies.set(COOKIE, cookie)
        assert confirm(c, draft).json()["ticket_id"] == ticket
        assert c.get("/tickets/" + ticket).json()["status"] == "pending_review"
        assert len(c.get("/conversations/" + a["conversation_id"]).json()["turns"]) == 2
        assert sql("SELECT count(*) FROM tickets") == [(1,)]


def test_idempotent_message_and_metadata(client, sql):
    once = send(client, "K31 E04", client_id="one")
    twice = send(client, "K31 E04", client_id="one")
    assert once == twice
    assert client.post("/ask", json={"message": "K46", "client_id": "one"}).status_code == 409
    assert sql("SELECT COUNT(*) FROM turns") == [(1,)]
    key = once["conversation_id"]
    chat = client.patch(
        "/conversations/" + key, json={"title": "排查笔记", "pinned": True, "archived": True}
    ).json()
    assert chat["pinned"] and chat["archived"]
    send(client, "K46", key)
    chat = client.get("/conversations/" + key).json()
    assert not chat["archived"] and chat["title"] == "排查笔记"


def test_automatic_demo_is_repeatable_and_has_no_tickets(database_path, sql):
    for _ in range(2):
        with running_server(create_app(Settings(db=database_path, demo=True))):
            assert sql("SELECT COUNT(*) FROM conversations WHERE example=1") == [(5,)]
            assert sql("SELECT COUNT(*) FROM drafts") == [(0,)]
            assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]
            assert sql("SELECT COUNT(*) FROM orders") == [(3,)]
