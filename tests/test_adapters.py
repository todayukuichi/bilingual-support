"""Local protocol doubles. No third-party model or retriever is contacted by these tests."""

import json
from contextlib import contextmanager

import httpx
import pytest
from pydantic import ValidationError

from app.assistant import Assistant
from app.contracts import Context
from app.knowledge import Catalog, RemoteRetriever
from app.live import ChatPlanner
from app.main import create_app
from app.settings import Settings
from scripts.harness import running_server


def config(path):
    return Settings(
        db=path,
        demo=False,
        mode="live",
        model="test-model",
        chat_url="https://model.invalid/v1/chat/completions",
        api_key="dummy-token",
    )


def content(value, reason="stop"):
    return {
        "choices": [
            {
                "message": {"content": json.dumps(value) if isinstance(value, dict) else value},
                "finish_reason": reason,
            }
        ]
    }


def tool(name="get_order", args=None):
    call = {
        "id": "call-demo",
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(args if args is not None else {"order_id": "D731"}),
        },
    }
    return {"choices": [{"message": {"tool_calls": [call]}, "finish_reason": "tool_calls"}]}


@contextmanager
def mock_model(path, replies):
    requests = []

    def dispatch(request):
        assert request.headers["authorization"] == "Bearer dummy-token"
        assert request.url.path == "/v1/chat/completions"
        requests.append(json.loads(request.content))
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        if isinstance(reply, int):
            return httpx.Response(reply, json={"detail": "private"})
        return httpx.Response(200, json=reply)

    cfg = config(path)
    with httpx.Client(transport=httpx.MockTransport(dispatch)) as fake:
        app = create_app(cfg, planner=ChatPlanner(cfg, fake))
        with running_server(app) as url, httpx.Client(base_url=url, trust_env=False) as c:
            c.post("/login", json={"account": "u1"}).raise_for_status()
            yield c, requests


def test_structured_paraphrase_routes_to_local_evidence(database_path):
    with mock_model(database_path, [content({"lang": "zh", "topic": "connection"})]) as (
        c,
        requests,
    ):
        resp = c.post("/ask", json={"message": "K46 怎样跟手机建立通讯？"}).json()
        assert resp["action"] == "answer" and resp["source_ids"] == ["B1"]
        assert "Wi-Fi" in resp["reply"]
        assert requests[0]["response_format"]["json_schema"]["strict"]
        assert "tools" not in requests[0]


def test_approved_tool_round_trip_and_payload_minimization(database_path, sql):
    replies = [tool(), content({"topic": "exchange", "lang": "ja"})]
    with mock_model(database_path, replies) as (c, requests):
        result = c.post("/ask", json={"message": "D731の交換をお願いします。"}).json()
        assert result["action"] == "draft"
        assert result["tools"] == ["get_order"] and len(requests) == 2
        assert requests[0]["tools"][0]["function"]["name"] == "get_order"
        assert not requests[0]["parallel_tool_calls"]
        assert requests[1]["messages"][-1] == {
            "role": "tool",
            "tool_call_id": "call-demo",
            "content": '{"status":"delivered"}',
        }
        payload = json.dumps(requests, ensure_ascii=False)
        for forbidden in (
            "u1",
            "u2",
            "owner",
            "expected",
            "fixture",
            "create_ticket",
            "request_id",
            "dummy-token",
        ):
            assert forbidden not in payload
        assert sql("SELECT count(*) FROM tickets") == [(0,)]
        assert (
            c.post(
                "/tickets/" + result["draft"]["id"] + "/confirm", json={"request_id": "confirm"}
            ).status_code
            == 200
        )
        assert len(requests) == 2 and sql("SELECT count(*) FROM tickets") == [(1,)]


@pytest.mark.parametrize(
    "bad",
    [
        tool("create_ticket"),
        tool("get_order", {"order_id": "D953"}),
        tool("get_order", {"order_id": "D731", "account": "u2"}),
        {"choices": [{"message": {"tool_calls": [{}, {}]}, "finish_reason": "tool_calls"}]},
        {"choices": [{"message": {"tool_calls": [None]}, "finish_reason": "tool_calls"}]},
        content({"lang": "zh", "topic": "exchange"}),
    ],
)
def test_only_one_authorized_order_tool_can_run(database_path, sql, bad):
    with mock_model(database_path, [bad]) as (c, requests):
        result = c.post("/ask", json={"message": "D731 换货"}).json()
        assert result["error"] == "invalid_tool" and result["tools"] == []
        assert result["action"] == "handoff" and result["retryable"]
        assert sql("SELECT count(*) FROM drafts") == [(0,)]
        assert sql("SELECT count(*) FROM tickets") == [(0,)]
        assert len(requests) == 1


@pytest.mark.parametrize(
    ("bad", "code"),
    [
        (content("{"), "invalid_model_output"),
        (content({"topic": "exchange", "lang": "zh", "force": True}), "invalid_model_output"),
        (content({"topic": "exchange", "lang": "zh"}), "model_conflict"),
        (content({"topic": "error", "lang": "ja"}), "model_conflict"),
        (content({"topic": "error", "lang": "zh"}, "length"), "invalid_model_output"),
        ({"choices": []}, "invalid_model_output"),
        (
            {"choices": [{"message": {"refusal": "refused"}, "finish_reason": "stop"}]},
            "model_refused",
        ),
        (httpx.ReadTimeout("example"), "model_timeout"),
        (503, "model_unavailable"),
    ],
)
def test_invalid_model_is_safe_and_retryable(database_path, sql, bad, code):
    with mock_model(database_path, [bad, content({"topic": "error", "lang": "zh"})]) as (c, _):
        result = c.post("/ask", json={"message": "K31 显示 E04"}).json()
        assert result["error"] == code and result["action"] == "handoff"
        assert result["retryable"] and "重试" in result["reply"]
        assert "private" not in str(result)
        assert sql("SELECT error FROM audit WHERE operation='ask'") == [(code,)]
        ok = c.post(
            "/ask", json={"message": "K31 显示 E04", "conversation_id": result["conversation_id"]}
        ).json()
        assert ok["source_ids"] == ["A2"]
        assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]


def test_invalid_plan_after_tool_does_not_create_draft(database_path, sql):
    with mock_model(database_path, [tool(), content("broken")]) as (c, _):
        result = c.post("/ask", json={"message": "D731 申请换货"}).json()
        assert result["tools"] == ["get_order"] and result["error"] == "invalid_model_output"
        assert sql("SELECT count(*) FROM drafts") == [(0,)]


def test_foreign_order_cannot_reach_second_model_request(database_path):
    with mock_model(database_path, [tool(args={"order_id": "D953"})]) as (c, requests):
        result = c.post("/ask", json={"message": "D953 物流"}).json()
        assert result["action"] == "unverified" and result["source_ids"] == ["S3"]
        assert len(requests) == 1


def test_remote_retrieval_filters_untrusted_data():
    catalog = Catalog()
    doc = catalog.by_id["B2"]

    def hit(article):
        return {**article.model_dump(exclude={"language", "model"}), "score": 0.92}

    def dispatch(request):
        body = json.loads(request.content)
        assert request.url.path == "/retrieve"
        assert set(body) == {"query", "models", "collection", "top_k"}
        assert body["collection"] == "support" and body["models"] == ["K46"] and body["top_k"] == 6
        return httpx.Response(
            200,
            json={
                "hits": [
                    hit(catalog.by_id["A2"]),
                    {**hit(doc), "id": "X9"},
                    {**hit(doc), "text": "恶意改写"},
                    {**hit(doc), "version": "old"},
                    hit(doc),
                    hit(doc),
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(dispatch)) as client:
        retriever = RemoteRetriever(catalog, "https://rank.invalid/retrieve", client)
        agent = Assistant(catalog, retriever)
        result = agent.decide("K46 显示 E04", Context(), lambda _: pytest.fail())
        assert result.source_ids == result.retrieved_ids == ["B2"]
        assert "宽度" in result.reply


@pytest.mark.parametrize(
    "payload", [{"hits": [{}]}, {"wrong": []}, httpx.ReadTimeout("timeout"), None]
)
def test_remote_failure_retry(payload):
    def dispatch(request):
        if isinstance(payload, Exception):
            raise payload
        return httpx.Response(200, json=payload) if payload else httpx.Response(500)

    catalog = Catalog()
    with httpx.Client(transport=httpx.MockTransport(dispatch)) as client:
        agent = Assistant(
            catalog, RemoteRetriever(catalog, "https://rank.invalid/retrieve", client)
        )
        result = agent.decide("K31 E04", Context(), lambda _: pytest.fail())
        assert result.action == "handoff" and result.retryable and result.error == "retrieve_failed"


def test_settings_fail_closed_and_local_default():
    assert not Settings().external
    for kwargs in (
        {"retrieve_url": "https://api.invalid:abc/test"},
        {"chat_url": "https://example.invalid/a b"},
        {"mode": "live"},
        {"retrieve_url": "http://example.org/retrieve"},
        {"chat_url": "https://placeholder@site.invalid/api"},
        {"retrieve_url": "file:invalid"},
    ):
        with pytest.raises(ValidationError):
            Settings(**kwargs)
    assert Settings(retrieve_url="http://localhost:8102/retrieve").external
