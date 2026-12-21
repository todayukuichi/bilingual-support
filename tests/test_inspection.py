import pytest

from scripts.inspect_db import inspect


def test_operator_inspection_filters_owners_and_avoids_customer_data(client, database_path, sql):
    body = {"message": "D731 申请换货"}
    row = client.post("/ask", json=body).raise_for_status().json()
    url = "/tickets/" + row["draft"]["id"] + "/confirm"
    for _ in range(2):
        client.post(url, json={"request_id": "inspect-test"}).raise_for_status()
    before = sql("SELECT count(*) FROM audit")
    report = inspect(database_path, "u1")
    assert report["counts"] == {"conversations": 1, "turns": 2, "drafts": 1, "tickets": 1}
    assert report["integrity"] == "ok"
    assert report["tickets"][0]["status"] == "pending_review"
    assert [r["outcome"] for r in report["confirmation_attempts"]] == ["replayed", "created"]
    assert not inspect(database_path, "u2")["tickets"]
    assert body["message"] not in str(report)
    assert sql("SELECT count(*) FROM audit") == before
    with pytest.raises(ValueError):
        inspect(database_path, "foo")
