"""The two business tools. The authenticated account is always supplied by the server."""

import secrets
from time import perf_counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from .contracts import ToolEvent
from .storage import ConfirmationReceipt, Draft, Order, Ticket


class Problem(Exception):
    def __init__(self, status: int, code: str, detail: str):
        self.status = status
        self.code = code
        self.detail = detail
        super().__init__(detail)


def elapsed(start: float) -> float:
    return round((perf_counter() - start) * 1000, 3)


class OrderService:
    """Local fixture store. Tests can substitute a service, never via an HTTP field."""

    def get_order(self, db: Session, account: str, order_id: str) -> Order | None:
        return db.scalar(select(Order).where(Order.id == order_id, Order.owner == account))


def get_order(service: OrderService, db: Session, account: str, order_id: str) -> ToolEvent:
    start = perf_counter()
    try:
        order = service.get_order(db, account, order_id)
    except TimeoutError:
        return ToolEvent(
            name="get_order", outcome="timeout", elapsed_ms=elapsed(start), error="order_timeout"
        )
    if not order or order.owner != account or order.id != order_id:
        return ToolEvent(
            name="get_order",
            outcome="unverified",
            elapsed_ms=elapsed(start),
            error="order_unverified",
        )
    if order.status not in ("delivered", "in_transit"):
        return ToolEvent(
            name="get_order",
            outcome="unknown_status",
            elapsed_ms=elapsed(start),
            error="unknown_status",
        )
    return ToolEvent(
        name="get_order",
        outcome="ok",
        elapsed_ms=elapsed(start),
        data={"order_id": order.id, "model": order.model, "status": order.status},
    )


def create_ticket(
    db: Session,
    service: OrderService,
    owner: str,
    draft: Draft,
    request_id: str,
    calls: list[ToolEvent],
) -> tuple[Ticket, bool]:
    """Only run in a confirmation transaction. Replays do not depend on current logistics."""
    start = perf_counter()
    try:
        if draft.owner != owner:
            raise Problem(404, "not_found", "未找到申请")
        receipt = db.get(ConfirmationReceipt, (owner, request_id))
        if receipt:
            previous = db.scalar(
                select(Ticket).where(Ticket.owner == owner, Ticket.id == receipt.ticket_id)
            )
        else:
            previous = db.scalar(
                select(Ticket).where(Ticket.owner == owner, Ticket.request_id == request_id)
            )
        if previous and previous.draft_id != draft.id:
            raise Problem(409, "request_conflict", "此请求编号已用于另一份申请，请刷新后核对。")
        previous = previous or db.scalar(
            select(Ticket).where(Ticket.owner == owner, Ticket.draft_id == draft.id)
        )
        if previous:
            if not receipt:
                db.add(
                    ConfirmationReceipt(owner=owner, request_id=request_id, ticket_id=previous.id)
                )
            calls.append(
                ToolEvent(
                    name="create_ticket",
                    outcome="replayed",
                    elapsed_ms=elapsed(start),
                    data={"ticket_id": previous.id, "status": previous.status, "replayed": True},
                )
            )
            return previous, True
        if draft.state != "pending":
            raise Problem(409, "draft_closed", "该草稿已取消，请重新核对订单。")

        verification = get_order(service, db, owner, draft.order_id)
        calls.append(verification)
        if verification.outcome == "timeout":
            raise Problem(
                503, "order_timeout", "订单服务暂时不可用，未登记申请，请稍后重试或转人工。"
            )
        if verification.error:
            raise Problem(409, "order_unverified", "未能核对订单，请确认账号或订单号。")
        if verification.data["status"] != "delivered" or verification.data["model"] != draft.model:
            raise Problem(409, "order_changed", "订单信息已变化，未登记申请，请重新核对。")

        ticket = Ticket(
            id="TK-" + secrets.token_hex(5).upper(),
            owner=owner,
            draft_id=draft.id,
            conversation_id=draft.conversation_id,
            order_id=draft.order_id,
            model=draft.model,
            request_id=request_id,
            status="pending_review",
        )
        draft.state = "confirmed"
        db.add(ticket)
        db.flush()
        db.add(ConfirmationReceipt(owner=owner, request_id=request_id, ticket_id=ticket.id))
        calls.append(
            ToolEvent(
                name="create_ticket",
                outcome="created",
                elapsed_ms=elapsed(start),
                data={"ticket_id": ticket.id, "status": ticket.status, "replayed": False},
            )
        )
        return ticket, False
    except Problem as exc:
        calls.append(
            ToolEvent(
                name="create_ticket", outcome="rejected", elapsed_ms=elapsed(start), error=exc.code
            )
        )
        raise
