import pytest


def ask(client, message, chat=None):
    return (
        client.post("/ask", json={"message": message, "conversation_id": chat})
        .raise_for_status()
        .json()
    )


@pytest.mark.parametrize(
    ("message", "action"),
    [
        ("D731の交換は希望していません。届いたかどうかだけ教えてください。", "status"),
        ("我只是想了解一下 D731 换货需要哪些材料，先不用申请", "handoff"),
        ("D731 可以换货吗？", "handoff"),
        ("D731の交換は可能ですか？", "handoff"),
        ("D731の交換に必要な書類を教えてください", "handoff"),
        ("D731 我不想换货，只查物流", "status"),
        ("D731 只是咨询换货流程", "handoff"),
    ],
)
def test_exchange_information(client, sql, message, action):
    row = ask(client, message)
    assert row["action"] == action
    assert row["tools"] == (["get_order"] if action == "status" else [])
    assert sql("SELECT id FROM drafts") == []


@pytest.mark.parametrize(
    "message",
    [
        "先不换了，帮我取消刚才的申请",
        "やっぱりやめます。",
        "我不想换货了",
        "交換は希望していません。",
        "撤回刚才的换货申请",
        "交換申請を取り消してください。",
    ],
)
def test_withdrawal_blocks_old_confirmation(client, sql, message):
    first = ask(client, "D731 换货")
    draft = first["draft"]["id"]
    ask(client, message, first["conversation_id"])
    response = client.post(f"/tickets/{draft}/confirm", json={"request_id": "stale-click"})
    assert response.status_code == 409
    assert sql("SELECT state FROM drafts") == [("cancelled",)]
    assert sql("SELECT id FROM tickets") == []
    again = ask(client, "D731の交換をお願いします", first["conversation_id"])
    assert again["draft"]["id"] != draft
    assert sql("SELECT id FROM tickets") == []


@pytest.mark.parametrize(
    "message",
    [
        "D731 换货需要哪些材料？",
        "交換の条件について教えてください。",
        "如何取消换货申请？",
        "交換申請をキャンセルできますか？",
        "不要取消换货申请",
        "D842 取消换货申请",
    ],
)
def test_question_or_other_order_keeps_pending(client, sql, message):
    first = ask(client, "D731 申请换货")
    ask(client, message, first["conversation_id"])
    assert sql("SELECT id,state FROM drafts") == [(first["draft"]["id"], "pending")]
    assert sql("SELECT id FROM tickets") == []


def test_withdrawal_and_tracking(client, sql):
    first = ask(client, "D731 申请换货")
    row = ask(
        client,
        "D731の交換は希望していません。届いたかどうかだけ教えてください。",
        first["conversation_id"],
    )
    assert row["action"] == "status" and "配達済み" in row["reply"]
    assert row["draft"]["state"] == "cancelled"
    assert sql("SELECT id FROM tickets") == []
