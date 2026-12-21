import json

from scripts.harness import server_client


def events(c, **body):
    with c.stream("POST", "/ask/stream", json=body) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        event = ""
        for line in r.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            elif line.startswith("data: "):
                yield event, json.loads(line[6:])


def test_actual_progress_and_committed_result(client, sql):
    rows = list(events(client, message="Ｋ３１のＥ０４です", client_id="stream-key"))
    assert [v["stage"] for k, v in rows if k == "stage"] == [
        "context",
        "intent",
        "retrieve",
        "save",
    ]
    assert len({v["trace_id"] for _, v in rows}) == 1
    assert rows[-1][0] == "result" and rows[-1][1]["source_ids"] == ["A2"]
    assert sql("SELECT count(*) FROM turns") == [(1,)]
    duplicate = client.post(
        "/ask", json={"message": "Ｋ３１のＥ０４です", "client_id": "stream-key"}
    ).json()
    assert duplicate == rows[-1][1]
    assert sql("SELECT count(*) FROM turns") == [(1,)]


def test_order_stream_never_writes_ticket(client, sql):
    rows = list(events(client, message="D731 换货"))
    assert [v["stage"] for k, v in rows if k == "stage"] == ["context", "intent", "order", "save"]
    assert rows[-1][1]["action"] == "draft"
    assert sql("SELECT count(*) FROM tickets") == [(0,)]


def test_stream_error_and_auth(database_path):
    with server_client(database_path) as c:
        assert c.post("/ask/stream", json={"message": "hi"}).status_code == 401
        c.post("/login", json={"account": "u1"})
        assert (
            c.post("/ask/stream", json={"message": "hi", "fixture": "timeout"}).status_code == 422
        )
        rows = list(events(c, message="你好", conversation_id="c_" + "c" * 24))
        assert rows[-1][0] == "error"
        assert rows[-1][1]["status"] == 404
        assert not any(k == "result" for k, _ in rows)
