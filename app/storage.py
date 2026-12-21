"""Account-scoped SQLite storage. Use a short explicit write transaction for mutations."""

import json
import secrets
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    create_engine,
    event,
    text,
)
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .settings import DATA


def uid(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


def now_ms() -> int:
    return time.time_ns() // 1_000_000


class Base(DeclarativeBase):
    pass


class Meta(Base):
    __tablename__ = "meta"
    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str]


class LoginSession(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(primary_key=True)
    owner: Mapped[str]
    expires: Mapped[int]


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[str] = mapped_column(primary_key=True)
    owner: Mapped[str]
    model: Mapped[str]
    status: Mapped[str]


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("id", "owner"),
        Index("by_owner_recent", "owner", "updated_at"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    owner: Mapped[str]
    title: Mapped[str]
    custom_title: Mapped[bool] = mapped_column(default=False)
    context: Mapped[dict[str, Any]] = mapped_column(JSON)
    pinned: Mapped[bool] = mapped_column(default=False)
    archived: Mapped[bool] = mapped_column(default=False)
    example: Mapped[bool] = mapped_column(default=False)
    revision: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[int] = mapped_column(default=now_ms)
    updated_at: Mapped[int] = mapped_column(default=now_ms)


class Draft(Base):
    __tablename__ = "drafts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "owner"], ["conversations.id", "conversations.owner"]
        ),
        UniqueConstraint("id", "owner", "conversation_id"),
        CheckConstraint("state IN ('pending','confirmed','cancelled')"),
        Index(
            "pending_order_per_chat",
            "owner",
            "conversation_id",
            unique=True,
            sqlite_where=text("state = 'pending'"),
        ),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    owner: Mapped[str]
    conversation_id: Mapped[str]
    order_id: Mapped[str]
    model: Mapped[str]
    lang: Mapped[str]
    summary: Mapped[str]
    state: Mapped[str] = mapped_column(default="pending")
    created_at: Mapped[int] = mapped_column(default=now_ms)


class Ticket(Base):
    __tablename__ = "tickets"
    __table_args__ = (
        UniqueConstraint("owner", "request_id"),
        UniqueConstraint("draft_id"),
        ForeignKeyConstraint(
            ["draft_id", "owner", "conversation_id"],
            ["drafts.id", "drafts.owner", "drafts.conversation_id"],
        ),
        CheckConstraint("status = 'pending_review'"),
    )
    id: Mapped[str] = mapped_column(primary_key=True)
    owner: Mapped[str]
    conversation_id: Mapped[str]
    draft_id: Mapped[str]
    request_id: Mapped[str]
    order_id: Mapped[str]
    model: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending_review")
    created_at: Mapped[int] = mapped_column(default=now_ms)


class ConfirmationReceipt(Base):
    """Bind even alternate replay keys to the same ticket within one account."""

    __tablename__ = "confirmation_receipts"
    owner: Mapped[str] = mapped_column(primary_key=True)
    request_id: Mapped[str] = mapped_column(primary_key=True)
    ticket_id: Mapped[str] = mapped_column(ForeignKey("tickets.id"))


class Turn(Base):
    __tablename__ = "turns"
    __table_args__ = (
        ForeignKeyConstraint(
            ["conversation_id", "owner"], ["conversations.id", "conversations.owner"]
        ),
        UniqueConstraint("owner", "client_id"),
        Index("conversation_turns", "conversation_id", "seq"),
    )
    seq: Mapped[int] = mapped_column(primary_key=True)
    id: Mapped[str] = mapped_column(unique=True)
    owner: Mapped[str]
    conversation_id: Mapped[str]
    client_id: Mapped[str | None]
    message: Mapped[str | None]
    decision: Mapped[dict[str, Any]] = mapped_column(JSON)
    draft_id: Mapped[str | None]
    ticket_id: Mapped[str | None]
    trace_id: Mapped[str]
    mode: Mapped[str]
    elapsed_ms: Mapped[float]
    created_at: Mapped[int] = mapped_column(default=now_ms)


class Audit(Base):
    __tablename__ = "audit"
    seq: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str]
    trace_id: Mapped[str] = mapped_column(index=True)
    request_id: Mapped[str | None]
    operation: Mapped[str]
    elapsed_ms: Mapped[float]
    error: Mapped[str | None]
    outcome: Mapped[str]
    created_at: Mapped[int] = mapped_column(default=now_ms)


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            URL.create("sqlite+pysqlite", database=str(path)),
            connect_args={"check_same_thread": False, "timeout": 12},
        )

        @event.listens_for(self.engine, "connect")
        def configure(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
            dbapi_connection.execute("PRAGMA busy_timeout=12000")
            dbapi_connection.execute("PRAGMA synchronous=NORMAL")

        self.read = sessionmaker(self.engine, expire_on_commit=False)

    @contextmanager
    def write(self) -> Iterator[Session]:
        # Serialize read-check-write even when requests arrive on different worker threads.
        with self.read() as session, session.begin():
            session.execute(text("BEGIN IMMEDIATE"))
            yield session

    def initialize(self):
        with self.engine.connect() as conn:
            conn.exec_driver_sql("PRAGMA journal_mode=WAL")
        Base.metadata.create_all(self.engine)
        with self.write() as session:
            if session.get(Meta, "orders") is None:
                orders = json.loads((DATA / "orders.json").read_text(encoding="utf-8"))
                session.add_all(Order(**row) for row in orders)
                session.add(Meta(name="orders", value="1"))

    def close(self):
        self.engine.dispose()
