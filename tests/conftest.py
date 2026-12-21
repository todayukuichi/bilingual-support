import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from scripts.harness import server_client


@pytest.fixture
def database_path(tmp_path):
    return tmp_path / "spec.sqlite3"


@pytest.fixture
def client(database_path: Path):
    with server_client(database_path) as c:
        c.post("/login", json={"account": "u1"}).raise_for_status()
        yield c


@pytest.fixture
def sql(database_path):
    def run(query, params=()):
        with closing(sqlite3.connect(database_path)) as db, db:
            return db.execute(query, params).fetchall()

    return run
