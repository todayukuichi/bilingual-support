"""Additional walk-throughs for ambiguous follow-ups, width lists and cancelled intent."""

import pytest

from app.assistant import Assistant
from app.contracts import Context
from app.knowledge import Catalog, LocalRetriever
from app.language import interpret


@pytest.fixture(scope="module")
def assistant():
    catalog = Catalog()
    return Assistant(catalog, LocalRetriever(catalog))


def no_lookup(_):
    pytest.fail("No order lookup should run")


@pytest.mark.parametrize(
    "message",
    [
        "另一个订单要换货",
        "帮我给另一单申请换货",
        "我有一笔新订单要换货",
        "别的订单呢？",
        "订单号是 1234 请换货",
        "我想要换货，订单编号是 ABC",
        "別の注文を交換したいです。",
        "ほかの注文の配送状況は？",
        "次の注文ですが、交換をお願いします。",
        "注文番号は１２３４です。交換をお願いします。",
    ],
)
def test_request_for_another_order_does_not_reuse_the_old_one(assistant, message):
    old = Context(topic="order", order_id="D731", models=["K31"])
    result = assistant.decide(message, old, no_lookup)
    assert result.action == "clarify" and result.context.awaiting == "order"
    assert not result.context.order_id and not result.context.models
    assert not result.events


@pytest.mark.parametrize(
    "message",
    [
        "D731 我暂时不换货",
        "D731 不用再给我换机了。",
        "D731 取消换新",
        "注文 D731 の交換は不要です",
        "D731 は交換したくありません。",
        "D731 交換しないでください",
        "D731 ラベルロールを交換する方法は？",
    ],
)
def test_declined_exchange_or_replacing_supplies_is_not_a_new_application(message):
    assert interpret(message, Context()).topic != "exchange"


def test_correction_followed_by_missing_and_replacement_order(client, sql):
    first = client.post("/ask", json={"message": "D731 已经送到了吗"}).raise_for_status().json()

    def say(text):
        body = {"message": text, "conversation_id": first["conversation_id"]}
        return client.post("/ask", json=body).raise_for_status().json()

    negative = say("我不需要更换机器，只想查一下订单 D731")
    assert negative["action"] == "status" and negative["tools"] == ["get_order"]
    next_order = say("另一笔订单我要换货")
    assert next_order["action"] == "clarify" and not next_order["tools"]
    for_order = say("Ｄ８４２")
    assert for_order["action"] == "status" and "运输中" in for_order["reply"]
    assert sql("SELECT COUNT(*) FROM drafts") == [(0,)]
    assert sql("SELECT COUNT(*) FROM tickets") == [(0,)]


@pytest.mark.parametrize(
    ("message", "source"),
    [("機種はＫ４６です。", "B2"), ("型式は K31 です", "A2"), ("机型是K46。", "B2")],
)
def test_natural_model_follow_up(assistant, message, source):
    old = interpret("画面にＥ０４と出ます。", Context())
    result = assistant.decide(message, old, no_lookup)
    assert result.source_ids == [source]


def test_compact_error_code_and_unknown_model(assistant):
    result = assistant.decide("Ｋ３１Ｅ０４が出ました", Context(), no_lookup)
    assert result.source_ids == ["A2"] and result.context.lang == "ja"
    unknown = assistant.decide("K310E04 报错", Context(models=["K31"]), no_lookup)
    assert unknown.action == "handoff"
    assert assistant.decide("K46E05", Context(), no_lookup).action == "handoff"


@pytest.mark.parametrize(
    "query", ["K31 支持 18 和 19 毫米吗", "K46 で 18mm と 19mm は使えますか", "K31 支持 12/19mm 吗"]
)
def test_incomplete_width_evidence_declines_the_whole_comparison(assistant, query):
    result = assistant.decide(query, Context(), no_lookup)
    assert result.action == "handoff" and result.source_ids == ["S2"]


def test_multiple_widths_survive_clarification_and_model_switch(assistant):
    first = assistant.decide("１２、１８ｍｍは両方使えますか？", Context(), no_lookup)
    assert first.action == "clarify"
    a = assistant.decide("K31", first.context, no_lookup)
    b = assistant.decide("那 K46 呢", a.context, no_lookup)
    assert a.source_ids == ["A3"] and "12 mm" in a.reply and "18 mm" in a.reply
    assert b.source_ids == ["B3"] and "不支持 12 毫米" in b.reply and "支持 18 毫米" in b.reply
    assert "15 毫米" not in b.reply


def test_review_status_and_textual_confirmation_do_not_create_another_application(client, sql):
    first = client.post("/ask", json={"message": "D731 申请换货"}).raise_for_status().json()
    chat = first["conversation_id"]

    def follow_up(message):
        body = {"conversation_id": chat, "message": message}
        row = client.post("/ask", json=body).raise_for_status().json()
        assert row["action"] == "handoff" and row["source_ids"] == ["S1"]
        assert not row["tools"] and not row["draft"] and not row["ticket"]
        return row["reply"]

    assert "界面确认" in follow_up("确认提交")
    assert sql("SELECT count(*) FROM tickets") == [(0,)]
    endpoint = f"/tickets/{first['draft']['id']}/confirm"
    client.post(endpoint, json={"request_id": "review-demo"}).raise_for_status()
    assert "人工审核" in follow_up("通过了吗？")
    assert "人工审核" in follow_up("D731 的换货进度怎么样？")
    assert "審査" in follow_up("D731 の交換申請は承認されましたか？")
    assert sql("SELECT state FROM drafts") == [("confirmed",)]
    assert sql("SELECT status FROM tickets") == [("pending_review",)]
