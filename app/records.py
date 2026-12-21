"""Account-filtered read models, audit records and public representations."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .contracts import Decision, ToolEvent
from .language import TOPIC_LABELS
from .storage import Audit, Conversation, Draft, Ticket, Turn
from .tools import Problem


def owned(db: Session, model, owner: str, key: str):
    entity = db.scalar(select(model).where(model.id == key, model.owner == owner))
    if entity is None:
        raise Problem(404, "not_found", "未找到记录。")
    return entity


def audit(
    db: Session,
    owner: str,
    trace: str,
    request_id: str | None,
    operation: str,
    latency: float,
    outcome: str,
    error: str | None = None,
    events: list[ToolEvent] | None = None,
):
    for event in events or []:
        db.add(
            Audit(
                owner=owner,
                trace_id=trace,
                request_id=request_id,
                operation=event.name,
                elapsed_ms=event.elapsed_ms,
                error=event.error,
                outcome=event.outcome,
            )
        )
    db.add(
        Audit(
            owner=owner,
            trace_id=trace,
            request_id=request_id,
            operation=operation,
            elapsed_ms=latency,
            error=error,
            outcome=outcome,
        )
    )


def draft_info(row: Draft) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "order_id": row.order_id,
        "model": row.model,
        "lang": row.lang,
        "summary": row.summary,
        "state": row.state,
        "created_at": row.created_at,
    }


def ticket_info(row: Ticket) -> dict:
    return {
        "id": row.id,
        "conversation_id": row.conversation_id,
        "draft_id": row.draft_id,
        "order_id": row.order_id,
        "model": row.model,
        "status": row.status,
        "created_at": row.created_at,
        "request_id": row.request_id,
    }


def conversation_info(row: Conversation) -> dict:
    return {
        "id": row.id,
        "title": row.title,
        "context": row.context,
        "intent": TOPIC_LABELS[row.context["topic"]],
        "pinned": row.pinned,
        "archived": row.archived,
        "example": row.example,
        "revision": row.revision,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def turn_info(row: Turn, draft: Draft | None = None, ticket: Ticket | None = None) -> dict:
    decision = Decision.model_validate(row.decision)
    return {
        **decision.model_dump(),
        "source_ids": decision.source_ids,
        "tools": decision.tools,
        "intent": TOPIC_LABELS[decision.context.topic],
        "id": row.id,
        "conversation_id": row.conversation_id,
        "message": row.message,
        "draft": draft_info(draft) if draft else None,
        "ticket": ticket_info(ticket) if ticket else None,
        "trace_id": row.trace_id,
        "mode": row.mode,
        "elapsed_ms": row.elapsed_ms,
        "created_at": row.created_at,
    }


def turn_lookup(db: Session, row: Turn) -> dict:
    draft = owned(db, Draft, row.owner, row.draft_id) if row.draft_id else None
    ticket = owned(db, Ticket, row.owner, row.ticket_id) if row.ticket_id else None
    return turn_info(row, draft, ticket)


def conversations(db: Session, owner: str) -> list[dict]:
    last = (
        select(Turn.conversation_id, func.max(Turn.seq).label("last_seq"))
        .where(Turn.owner == owner)
        .group_by(Turn.conversation_id)
        .subquery()
    )
    rows = db.execute(
        select(Conversation, Turn)
        .join(last, Conversation.id == last.c.conversation_id)
        .join(Turn, Turn.seq == last.c.last_seq)
        .where(Conversation.owner == owner)
        .order_by(Conversation.pinned.desc(), Conversation.updated_at.desc(), Turn.seq.desc())
    )
    return [
        {
            **conversation_info(chat),
            "preview": turn.message or turn.decision["reply"],
            "last_action": turn.decision["action"],
        }
        for chat, turn in rows
    ]


def history(db: Session, owner: str, key: str) -> dict:
    chat = owned(db, Conversation, owner, key)

    def scoped(model):
        return select(model).where(model.owner == owner, model.conversation_id == key)

    drafts = {d.id: d for d in db.scalars(scoped(Draft))}
    tickets = {t.id: t for t in db.scalars(scoped(Ticket))}
    turns = [
        turn_info(row, drafts.get(row.draft_id), tickets.get(row.ticket_id))
        for row in db.scalars(scoped(Turn).order_by(Turn.seq))
    ]
    return {**conversation_info(chat), "turns": turns}


def tickets(db: Session, owner: str) -> dict:
    rows = db.scalars(
        select(Ticket).where(Ticket.owner == owner).order_by(Ticket.created_at.desc())
    )
    drafts = db.scalars(
        select(Draft)
        .where(Draft.owner == owner, Draft.state == "pending")
        .order_by(Draft.created_at.desc())
    )
    return {"tickets": [ticket_info(t) for t in rows], "drafts": [draft_info(d) for d in drafts]}


def trace_info(db: Session, owner: str, trace_id: str) -> list[dict]:
    rows = db.scalars(
        select(Audit).where(Audit.owner == owner, Audit.trace_id == trace_id).order_by(Audit.seq)
    )
    return [
        {
            "operation": row.operation,
            "request_id": row.request_id,
            "outcome": row.outcome,
            "error": row.error,
            "elapsed_ms": row.elapsed_ms,
            "created_at": row.created_at,
        }
        for row in rows
    ]
