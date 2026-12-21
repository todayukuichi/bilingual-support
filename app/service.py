"""Application transactions. No network IO is performed while acquiring a write lock."""

from time import perf_counter

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .assistant import Assistant, Progress, no_progress
from .contracts import Ask, Context, Decision, ToolEvent
from .language import ORDER, normalize, title_for, withdraws_exchange
from .records import audit, owned, turn_info, turn_lookup
from .storage import Conversation, Database, Draft, Meta, Order, Turn, now_ms, uid
from .tools import OrderService, Problem, create_ticket, elapsed, get_order


def _turn(chat: Conversation, decision: Decision, trace: str, mode: str, latency: float, **kwargs):
    chat.revision += 1
    chat.updated_at = now_ms()
    chat.context = decision.context.model_dump()
    return Turn(
        id=uid("m"),
        owner=chat.owner,
        conversation_id=chat.id,
        trace_id=trace,
        decision=decision.model_dump(),
        mode=mode,
        elapsed_ms=latency,
        **kwargs,
    )


def _draft(db: Session, chat: Conversation, decision: Decision, message: str) -> Draft | None:
    ctx = decision.context
    old = db.scalar(
        select(Draft).where(
            Draft.owner == chat.owner,
            Draft.conversation_id == chat.id,
            Draft.state == "pending",
        )
    )
    text = normalize(message)
    mentioned = {"D" + number for number in ORDER.findall(text)}
    if old and withdraws_exchange(text) and (not mentioned or mentioned == {old.order_id}):
        old.state = "cancelled"
        explanation = (
            "交換申請の下書きを取り消しました。申請は送信されていません。"
            if ctx.lang == "ja"
            else "已取消本次换货草稿，未登记工单。"
        )
        if ctx.topic == "order":
            decision.reply += " " + explanation
        else:
            decision.action = "cancel"
            decision.reply = explanation
        decision.note = "客户已撤回本会话的换货草稿，原草稿不可再提交。"
        db.flush()
        return old
    if old and ctx.order_id and ctx.order_id != old.order_id:
        old.state = "cancelled"
        db.flush()
    if decision.action != "draft":
        return None
    # The read tool can precede a slow model round trip. Check the snapshot against
    # the write transaction before displaying a usable draft.
    eligible = db.scalar(
        select(Order.id).where(
            Order.id == ctx.order_id,
            Order.owner == chat.owner,
            Order.model == ctx.models[0],
            Order.status == "delivered",
        )
    )
    if eligible is None:
        raise Problem(409, "order_changed", "未能核对订单，请确认账号或订单号后重试。")
    if old and old.state == "pending":
        if old.model == ctx.models[0] and old.lang == ctx.lang:
            return old
        old.state = "cancelled"
        db.flush()
    draft = Draft(
        id=uid("d"),
        owner=chat.owner,
        conversation_id=chat.id,
        order_id=ctx.order_id,
        model=ctx.models[0],
        lang=ctx.lang,
        summary=f"申请换货 · 订单 {ctx.order_id} · {ctx.models[0]} · 已送达",
    )
    db.add(draft)
    db.flush()
    return draft


def _duplicate(db: Session, owner: str, request: Ask) -> dict | None:
    if not request.client_id:
        return None
    row = db.scalar(select(Turn).where(Turn.owner == owner, Turn.client_id == request.client_id))
    if row is None:
        return None
    if row.message != request.message or (
        request.conversation_id and row.conversation_id != request.conversation_id
    ):
        raise Problem(409, "message_conflict", "消息编号已被使用，请刷新会话。")
    return turn_lookup(db, row)


class SupportService:
    def __init__(self, database: Database, assistant: Assistant, orders: OrderService, mode: str):
        self.database = database
        self.assistant = assistant
        self.orders = orders
        self.mode = mode

    def ask(
        self,
        owner: str,
        body: Ask,
        trace: str,
        *,
        example: bool = False,
        progress: Progress = no_progress,
    ) -> dict:
        start = perf_counter()
        calls: list[ToolEvent] = []
        try:
            return self._ask(owner, body, trace, example, progress, start, calls)
        except Problem as exc:
            with self.database.write() as db:
                audit(
                    db,
                    owner,
                    trace,
                    body.client_id,
                    "ask",
                    elapsed(start),
                    "rejected",
                    exc.code,
                    calls,
                )
            raise

    def _ask(
        self,
        owner: str,
        body: Ask,
        trace: str,
        example: bool,
        progress: Progress,
        start: float,
        calls: list[ToolEvent],
    ) -> dict:
        progress("context")
        previous = Context()
        revision = 0
        with self.database.read() as db:
            replay = _duplicate(db, owner, body)
            if body.conversation_id and not replay:
                old = owned(db, Conversation, owner, body.conversation_id)
                previous = Context.model_validate(old.context)
                revision = old.revision
        if replay:
            with self.database.write() as db:
                audit(db, owner, trace, body.client_id, "ask", elapsed(start), "replayed")
            return replay

        def lookup(order_id: str):
            with self.database.read() as reader:
                event = get_order(self.orders, reader, owner, order_id)
                calls.append(event)
                return event

        decision = self.assistant.decide(body.message, previous, lookup, progress)
        ctx = decision.context
        progress("save")
        with self.database.write() as db:
            if replay := _duplicate(db, owner, body):
                audit(
                    db,
                    owner,
                    trace,
                    body.client_id,
                    "ask",
                    elapsed(start),
                    "replayed",
                    events=decision.events,
                )
                return replay
            if body.conversation_id:
                chat = owned(db, Conversation, owner, body.conversation_id)
                if chat.revision != revision:
                    raise Problem(409, "stale_chat", "会话已在其他窗口更新，请刷新后重试。")
                chat.archived = False
                if not chat.custom_title and ctx.topic not in ("unknown", "unsupported"):
                    chat.title = title_for(ctx, body.message)
            else:
                chat = Conversation(
                    id=uid("c"),
                    owner=owner,
                    title=title_for(ctx, body.message),
                    revision=0,
                    context={},
                    example=example,
                )
                db.add(chat)
                db.flush()
            draft = _draft(db, chat, decision, body.message)
            turn = _turn(
                chat,
                decision,
                trace,
                self.mode,
                elapsed(start),
                client_id=body.client_id,
                message=body.message,
                draft_id=draft.id if draft else None,
            )
            db.add(turn)
            audit(
                db,
                owner,
                trace,
                body.client_id,
                "ask",
                turn.elapsed_ms,
                decision.action,
                decision.error,
                decision.events,
            )
            db.flush()
            return turn_info(turn, draft)

    def confirm(self, owner: str, draft_id: str, request_id: str, trace: str) -> dict:
        start = perf_counter()
        calls: list[ToolEvent] = []
        try:
            with self.database.write() as db:
                draft = owned(db, Draft, owner, draft_id)
                ticket, replayed = create_ticket(db, self.orders, owner, draft, request_id, calls)
                chat = owned(db, Conversation, owner, draft.conversation_id)
                if replayed:
                    turn = db.scalar(
                        select(Turn).where(Turn.owner == owner, Turn.ticket_id == ticket.id)
                    )
                    result = turn_info(turn, draft, ticket)
                    result.update(
                        trace_id=trace,
                        elapsed_ms=elapsed(start),
                        events=[e.model_dump() for e in calls],
                        tools=["create_ticket"],
                    )
                else:
                    ctx = Context(
                        lang=draft.lang,
                        topic="exchange",
                        order_id=draft.order_id,
                        models=[draft.model],
                    )
                    decision = self.assistant.confirmation(ctx, ticket.id, calls)
                    turn = _turn(
                        chat,
                        decision,
                        trace,
                        self.mode,
                        elapsed(start),
                        message=None,
                        draft_id=draft.id,
                        ticket_id=ticket.id,
                    )
                    db.add(turn)
                    db.flush()
                    result = turn_info(turn, draft, ticket)
                audit(
                    db,
                    owner,
                    trace,
                    request_id,
                    "confirm",
                    elapsed(start),
                    "replayed" if replayed else "created",
                    events=calls,
                )
                return {**result, "replayed": replayed, "ticket_id": ticket.id}
        except IntegrityError:
            # The complete ticket, receipt, and draft state transition have rolled back.
            for event in calls:
                if event.name == "create_ticket":
                    event.outcome = "rolled_back"
                    event.error = "database_error"
                    event.data = {}
            with self.database.write() as db:
                audit(
                    db,
                    owner,
                    trace,
                    request_id,
                    "confirm",
                    elapsed(start),
                    "rolled_back",
                    "database_error",
                    calls,
                )
            raise
        except Problem as exc:
            # Failure evidence must outlive a rollback. Never log cookies or raw user messages.
            with self.database.write() as db:
                audit(
                    db,
                    owner,
                    trace,
                    request_id,
                    "confirm",
                    elapsed(start),
                    "rejected",
                    exc.code,
                    calls,
                )
            raise

    def cancel(self, owner: str, draft_id: str, trace: str) -> dict:
        start = perf_counter()
        with self.database.write() as db:
            draft = owned(db, Draft, owner, draft_id)
            if draft.state != "pending":
                raise Problem(409, "draft_closed", "只有待确认的草稿可以取消。")
            draft.state = "cancelled"
            chat = owned(db, Conversation, owner, draft.conversation_id)
            ctx = Context(
                lang=draft.lang, topic="exchange", order_id=draft.order_id, models=[draft.model]
            )
            decision = Decision(
                action="cancel",
                context=ctx,
                sources=[self.assistant.catalog.exchange],
                reply="交換申請の下書きを取り消しました。申請は受け付けておりません。"
                if ctx.lang == "ja"
                else "已取消本次换货草稿，未登记工单。",
                note="客服已取消草稿，未登记工单。",
            )
            turn = _turn(
                chat, decision, trace, self.mode, elapsed(start), message=None, draft_id=draft.id
            )
            db.add(turn)
            audit(db, owner, trace, None, "cancel", elapsed(start), "cancelled")
            db.flush()
            return turn_info(turn, draft)

    def seed_demo(self):
        # Real offline calls for the initial walkthrough. No order writes, no external calls.
        with self.database.read() as db:
            if db.get(Meta, "examples"):
                return
        prompts = [
            ["K31 的保修期有多久？"],
            ["注文番号 D842 の荷物はどこですか？"],
            ["K31 和 K46 都支持 18 毫米标签卷吗？"],
            ["K46 はどうやって接続しますか？"],
            ["画面にＥ０４と出ます。", "K31 です。"],
        ]
        for i, messages in enumerate(prompts):
            key = None
            for j, message in enumerate(messages):
                row = self.ask(
                    "u1",
                    Ask(conversation_id=key, message=message, client_id=f"example-{i}-{j}"),
                    uid("tr"),
                    example=True,
                )
                key = row["conversation_id"]
        with self.database.write() as db:
            db.merge(Meta(name="examples", value="1"))
