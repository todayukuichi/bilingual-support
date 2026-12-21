"""Test events that occur between the order lookup and the final decision."""

from scripts.harness import server_client


def test_changed_order_cannot_become_a_draft_while_provider_is_running(database_path, sql):
    class ContextSwitch:
        def plan(self, message, previous, local, lookup):
            snapshot = lookup(local.order_id)
            assert snapshot.data["status"] == "delivered"
            sql("UPDATE orders SET owner='u2' WHERE id='D731'")
            return local

    with server_client(database_path, planner=ContextSwitch()) as client:
        client.post("/login", json={"account": "u1"}).raise_for_status()
        result = client.post("/ask", json={"message": "D731 申请换货"})
        assert result.status_code == 409
        assert result.json()["code"] == "order_changed"
        assert "u2" not in result.text
        for table in ("turns", "drafts", "tickets", "conversations"):
            assert sql(f"SELECT count(*) FROM {table}") == [(0,)]
        assert sql("SELECT operation,outcome FROM audit ORDER BY seq") == [
            ("get_order", "ok"),
            ("ask", "rejected"),
        ]


def test_retried_chat_preserves_one_change_and_audit_per_attempt(client, sql):
    body = {"message": "D731 换货", "client_id": "attempt-key"}
    first = client.post("/ask", json=body).raise_for_status()
    second = client.post("/ask", json=body).raise_for_status()
    assert first.json() == second.json()
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    assert sql("select count(*) from drafts") == [(1,)]
    assert sql("select operation,outcome from audit order by seq") == [
        ("get_order", "ok"),
        ("ask", "draft"),
        ("ask", "replayed"),
    ]
    trace = client.get("/traces/" + second.headers["x-request-id"]).raise_for_status().json()
    assert trace["operations"][0]["outcome"] == "replayed"
