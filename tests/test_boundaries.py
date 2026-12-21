"""Boundary cases and protocol doubles."""

import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi import FastAPI, Request

from app.assistant import Assistant
from app.contracts import Context
from app.knowledge import Catalog, LocalRetriever
from app.main import create_app
from app.settings import Settings
from app.tools import OrderService
from scripts.harness import TimedOutOrderService, running_server, server_client


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("K31 アプリ内でプリンターの登録手順を知りたいです", ["A1"]),
        ("K46 のアカウントをアプリに登録したい", ["S2"]),
        ("怎样在应用里添加设备 K31？", ["A1"]),
        ("K31 E04 需要换新的标签卷吗", ["A2"]),
        ("K46 Ｗｉ‑Ｆｉ 連接方法", ["B1"]),
        ("Ｋ３１ １２ｍｍ 和 １８ｍｍ 都能用吗", ["A3"]),
        ("K31 能装 12.5 毫米标签吗", ["S2"]),
        ("K46的18毫米标签卷需要多少钱", ["S2"]),
        ("给 D731 换货要运费吗", ["S2"]),
        ("D731 交換はしません。", ["S2"]),
        ("D731 我不需要换货了", ["S2"]),
        ("D731 我想取消订单", ["S2"]),
        ("D7319X 换货", ["S2"]),
        ("Ｄ００Ａ１ 交換をお願いします", ["S2"]),
    ],
)
def test_variant_wording(message, expected):
    catalog = Catalog()
    agent = Assistant(catalog, LocalRetriever(catalog))
    result = agent.decide(
        message, Context(topic="order", order_id="D731"), lambda _: pytest.fail("unexpected lookup")
    )
    assert result.source_ids == expected and not result.events


def test_order_id_followup_does_not_forget_model_mismatch(client, sql):
    first = client.post("/ask", json={"message": "我买的 K46 需要换货"}).json()
    assert first["context"]["awaiting"] == "order"
    reply = client.post(
        "/ask", json={"message": "Ｄ７３１", "conversation_id": first["conversation_id"]}
    ).json()
    assert reply["action"] == "handoff" and "不一致" in reply["reply"]
    assert sql("SELECT count(*) FROM drafts") == [(0,)]


def test_server_order_tool_is_read_only_and_scoped(client, sql):
    def query(key):
        return client.post("/orders/lookup", json={"order_id": key}).raise_for_status().json()

    assert query("D731") == {"order_id": "D731", "model": "K31", "status": "delivered"}
    assert query("D842")["status"] == "in_transit"
    assert query("D953") == query("D999")
    assert (
        client.post("/orders/lookup", json={"owner": "u2", "order_id": "D953"}).status_code == 422
    )
    assert sql("SELECT count(*) FROM audit WHERE operation='get_order'") == [(4,)]
    for table in ("conversations", "turns", "drafts", "tickets"):
        assert sql("SELECT count(*) FROM " + table) == [(0,)]


def test_expired_and_fake_sessions_are_invalid(client, sql):
    sql("UPDATE sessions SET expires = 1")
    assert client.get("/knowledge").status_code == 401
    assert client.get("/tickets", headers={"Cookie": "koto_session=u2"}).status_code == 401


def test_unknown_order_state_and_timeout_have_no_fallback(client, sql, tmp_path):
    sql("UPDATE orders SET status='pending_payment' WHERE id='D731'")
    reply = client.post("/ask", json={"message": "D731 申请换货"}).json()
    assert reply["error"] == "unknown_status" and reply["action"] == "handoff"
    assert reply["retryable"] and "送达" not in reply["reply"]
    with server_client(tmp_path / "timeout.sqlite3", orders=TimedOutOrderService()) as c:
        c.post("/login", json={"account": "u1"})
        assert c.post("/orders/lookup", json={"order_id": "D731"}).json()["status"] == "unavailable"


def test_session_revision_prevents_context_loss(database_path, sql):
    barrier = threading.Barrier(2)

    class SlowLookup(OrderService):
        def get_order(self, *args):
            barrier.wait(timeout=10)
            return super().get_order(*args)

    with server_client(database_path, orders=SlowLookup()) as c:
        c.post("/login", json={"account": "u1"})
        conversation = c.post("/ask", json={"message": "K46 E04"}).json()["conversation_id"]

        def post(order):
            return c.post(
                "/ask", json={"conversation_id": conversation, "message": order + " 查单"}
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(post, ["D731", "D842"]))
        assert sorted(r.status_code for r in replies) == [200, 409]
        assert next(r for r in replies if r.status_code == 409).json()["code"] == "stale_chat"
        assert sql("SELECT revision FROM conversations") == [(2,)]
        assert sql("SELECT COUNT(*) FROM turns") == [(2,)]


def test_database_constraint_rollback_and_retry(client, sql):
    # A local trigger makes the final chat write fail AFTER the tentative ticket INSERT.
    row = client.post("/ask", json={"message": "D731 换货"}).json()
    url = "/tickets/" + row["draft"]["id"] + "/confirm"
    sql("""CREATE TRIGGER force_rollback BEFORE INSERT ON turns
        WHEN NEW.ticket_id IS NOT NULL BEGIN SELECT RAISE(ABORT, 'simulated rollback'); END""")
    failure = client.post(url, json={"request_id": "rollback-demo"})
    assert failure.status_code == 503
    assert failure.json()["code"] == "database_error" and "trigger" not in failure.text
    assert sql("SELECT state FROM drafts") == [("pending",)]
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]
    assert sql("SELECT COUNT(*) FROM confirmation_receipts") == [(0,)]
    assert sql("SELECT outcome,error FROM audit WHERE operation='confirm'") == [
        ("rolled_back", "database_error")
    ]
    sql("DROP TRIGGER force_rollback")
    success = client.post(url, json={"request_id": "rollback-demo"})
    assert success.status_code == 200
    assert sql("SELECT state FROM drafts") == [("confirmed",)]
    assert sql("SELECT COUNT(*) FROM tickets") == [(1,)]
    with pytest.raises(sqlite3.IntegrityError):
        sql("UPDATE tickets SET status='approved'")


def test_real_http_configuration_against_local_protocol_doubles(database_path, sql, monkeypatch):
    upstream = FastAPI()
    calls = []

    @upstream.post("/chat/completions")
    async def chat(req: Request):
        body = await req.json()
        assert req.headers["authorization"] == "Bearer local-only"
        assert "tools" not in body and body["response_format"]["type"] == "json_schema"
        calls.append(("plan", body["model"]))
        return {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": json.dumps({"lang": "zh", "topic": "error"})},
                }
            ]
        }

    @upstream.post("/retrieve")
    async def retrieval(req: Request):
        body = await req.json()
        assert "authorization" not in req.headers and body["models"] == ["K46"]
        assert body["collection"] == "support"
        calls.append(("retrieve", body["collection"]))
        source = Catalog().by_id["B2"]
        return {"hits": [{**source.model_dump(), "score": 0.9}]}

    with running_server(upstream) as host:
        for key, value in {
            "CHAT_URL": host + "/chat/completions",
            "API_KEY": "local-only",
            "TIMEOUT": "5",
            "MODEL": "local-double",
            "DB": str(database_path),
            "MODE": "live",
            "DEMO": "true",
            "RETRIEVE_URL": host + "/retrieve",
        }.items():
            monkeypatch.setenv("KOTO_" + key, value)
        with (
            running_server(create_app()) as base,
            httpx.Client(base_url=base, trust_env=False) as c,
        ):
            assert not c.get("/health").json()["examples"] and not calls
            c.post("/login", json={"account": "u1"})
            row = c.post("/ask", json={"message": "K46 显示 E04"}).raise_for_status().json()
            assert row["source_ids"] == ["B2"] and "标签宽度" in row["reply"]
            assert "local-only" not in str(row)
        assert calls == [("plan", "local-double"), ("retrieve", "support")]
        assert sql("SELECT COUNT(*) FROM conversations") == [(1,)]


def test_secret_masked_on_configuration_errors():
    with pytest.raises(ValueError) as exc:
        Settings(mode="live", api_key="never-reflect-me")
    assert "never-reflect-me" not in str(exc.value)
