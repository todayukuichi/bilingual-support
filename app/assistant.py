"""Dialogue policy. Only this module decides which evidence is appropriate."""

from collections.abc import Callable
from typing import Protocol

from .contracts import Context, Decision, ToolEvent
from .knowledge import Catalog, RetrievalError, Retriever, select_sources
from .language import PRODUCT_TOPICS, interpret
from .rendering import render_all


class PlanError(Exception):
    """An invalid external proposal is always recoverable."""


type Lookup = Callable[[str], ToolEvent]
type Progress = Callable[[str], None]


def no_progress(_stage: str) -> None:
    pass


class Planner(Protocol):
    def plan(self, message: str, previous: Context, local: Context, lookup: Lookup) -> Context: ...


class Assistant:
    def __init__(self, catalog: Catalog, retriever: Retriever, planner: Planner | None = None):
        self.catalog = catalog
        self.retriever = retriever
        self.planner = planner

    def decide(
        self, message: str, previous: Context, lookup: Lookup, progress: Progress = no_progress
    ) -> Decision:
        progress("intent")
        ctx = interpret(message, previous)
        events: list[ToolEvent] = []

        def read_once(order_id: str) -> ToolEvent:
            if (
                events
                or not ctx.order_id
                or order_id != ctx.order_id
                or ctx.topic not in ("order", "exchange")
            ):
                raise PlanError("invalid_tool")
            progress("order")
            events.append(lookup(order_id))
            return events[0]

        if self.planner:
            try:
                progress("model")
                ctx = self.planner.plan(message, previous, ctx, read_once)
            except PlanError as exc:
                return self.retry(ctx, str(exc), events)
        if ctx.topic in ("order", "exchange"):
            if ctx.order_id and not events:
                read_once(ctx.order_id)
            return self.after_sales(ctx, events)
        if ctx.topic == "exchange_review":
            ja = "交換申請は担当者が内容を確認してから受け付けます。交換の可否は審査後に決まります。交換条件や必要書類、個別の審査状況については、サポート担当者にお問い合わせください。"
            zh = "换货申请需由客服核对并在界面确认登记，最终结果须经人工审核。具体条件、所需材料及审核进度请联系人工客服核实。"
            return Decision(
                action="handoff",
                context=ctx,
                sources=[self.catalog.exchange],
                reply=ja if ctx.lang == "ja" else zh,
                note="只说明登记与审核流程。请在售后工单页核对记录，本轮未生成草稿或登记工单。",
            )
        if ctx.topic not in PRODUCT_TOPICS or any(m not in self.catalog.models for m in ctx.models):
            return self.handoff(ctx)
        if not ctx.models:
            ctx.awaiting = "model"
            ja = "恐れ入りますが、お使いのプリンターの型番を教えていただけますか？"
            zh = "请问您使用的是哪款打印机？请提供型号，以便核对对应的处理方法。"
            return Decision(
                action="clarify",
                reply=ja if ctx.lang == "ja" else zh,
                context=ctx,
                sources=[self.catalog.insufficient],
                note="不同型号的处理方法不同。等待客户补充型号，暂不推断原因。",
            )

        try:
            # Context matters for a bare follow-up such as "K46 です".
            progress("retrieve")
            concept = {"error": "E04", "connection": "连接 接続", "width": "标签宽度 ラベルの幅"}[
                ctx.topic
            ]
            hits = self.retriever.search(f"{message} {concept}", ctx)
        except RetrievalError as exc:
            return self.retry(ctx, str(exc), events)
        retrieved = [hit.article.id for hit in hits]
        sources = select_sources(hits, ctx)
        answer = render_all(sources, ctx, ctx.lang)
        note = render_all(sources, ctx, "zh")
        if not answer or not note:
            return self.handoff(ctx, retrieved)
        if ctx.topic == "error":
            language = "日语" if ctx.lang == "ja" else "中文"
            ids = "、".join(d.id for d in sources)
            note = f"已核对 {'、'.join(ctx.models)} 型号，依据 {ids} 用{language}提供 E04 排查步骤。请跟进客户能否恢复打印。"
        return Decision(
            action="answer",
            reply=answer,
            note=note,
            context=ctx,
            sources=sources,
            retrieved_ids=retrieved,
        )

    def handoff(self, ctx: Context, retrieved: list[str] | None = None) -> Decision:
        ja = "申し訳ございません。現在の資料ではご質問の内容を確認できません。サポート担当者にご相談ください。"
        zh = "抱歉，现有资料不足以确认此问题。当前仅收录 K31、K46 的连接、E04 和标签宽度信息，建议联系人工客服核实。"
        return Decision(
            action="handoff",
            reply=ja if ctx.lang == "ja" else zh,
            note="当前资料无法支持完整答复，建议人工核实。尚未执行转接。",
            sources=[self.catalog.insufficient],
            context=ctx,
            retrieved_ids=retrieved or [],
        )

    def retry(self, ctx: Context, error: str, events: list[ToolEvent]) -> Decision:
        ja = "申し訳ございません。回答を確認できませんでした。しばらくしてからもう一度お試しいただくか、担当者にご相談ください。"
        zh = "暂时无法核实回答，请稍后重试或联系人工客服。"
        return Decision(
            action="handoff",
            reply=ja if ctx.lang == "ja" else zh,
            error=error,
            note="外部服务异常或返回内容未通过校验，未生成申请。可重试或转人工。",
            sources=[self.catalog.insufficient],
            context=ctx,
            retryable=True,
            events=events,
        )

    def after_sales(self, ctx: Context, events: list[ToolEvent]) -> Decision:
        jp = ctx.lang == "ja"
        exchange = ctx.topic == "exchange"
        policy = self.catalog.exchange if exchange else self.catalog.verification
        if not ctx.order_id:
            ctx.awaiting = "order"
            return Decision(
                action="clarify",
                context=ctx,
                sources=[policy],
                reply="ご注文番号を教えていただけますか？"
                if jp
                else "请提供订单号，以便核对您当前账号的订单。",
                note="尚缺订单号，未调用查单工具。",
            )
        event = events[0]
        common = {"context": ctx, "events": events}
        if event.outcome == "unverified":
            return Decision(
                action="unverified",
                sources=[self.catalog.verification],
                **common,
                reply="ご注文を確認できませんでした。アカウントとご注文番号をご確認ください。"
                if jp
                else "未能核对该订单，请确认当前账号或订单号。",
                note="未能核对订单。请客户确认账号或订单号，不披露其他信息。",
            )
        if event.error:
            return Decision(
                action="handoff",
                sources=[self.catalog.verification],
                error=event.error,
                **common,
                reply="ただいまご注文を確認できません。しばらくしてからもう一度お試しいただくか、担当者にご相談ください。"
                if jp
                else "暂时无法核对订单，请稍后重试或联系人工客服。",
                note="订单状态未确认，未生成申请。请重试或转人工。",
                retryable=True,
            )
        model = str(event.data["model"])
        if exchange and ctx.models and ctx.models != [model]:
            return Decision(
                action="handoff",
                sources=[self.catalog.exchange],
                **common,
                reply="ご指定の型番と注文内容が一致しません。ご注文番号をご確認いただくか、担当者にご相談ください。"
                if jp
                else "所述型号与订单不一致，请核对订单号或联系人工客服。",
                note="申请型号与核实结果不一致，未生成草稿。",
            )
        ctx.models = [model]
        order_id = ctx.order_id
        if event.data["status"] == "in_transit":
            ja = f"ご注文 {order_id} は現在配送中です。"
            zh = f"订单 {order_id} 正在运输中。"
            if exchange:
                ja += "お届け前のため、交換申請はまだお受けできません。到着までお待ちください。"
                zh += "尚未送达，暂不能提交换货申请，请耐心等待。"
            return Decision(
                action="status",
                reply=ja if jp else zh,
                note=zh,
                **common,
                sources=[self.catalog.exchange] if exchange else [],
            )
        if not exchange:
            zh = f"订单 {order_id} 已送达。"
            return Decision(
                action="status",
                reply=f"ご注文 {order_id} は配達済みです。" if jp else zh,
                note=zh,
                **common,
            )
        ja = (
            f"ご注文 {order_id}（{model}）は配達済みです。交換申請の下書きを作成しました。"
            "担当者の確認後に申請を受け付けます。交換の可否は審査後に決まります。"
        )
        zh = f"订单 {order_id}（{model}）已送达。换货申请草稿已生成，等待客服确认，登记后仍需人工审核。"
        return Decision(
            action="draft",
            sources=[self.catalog.exchange],
            **common,
            reply=ja if jp else zh,
            note=zh,
        )

    def confirmation(self, ctx: Context, ticket_id: str, calls: list[ToolEvent]) -> Decision:
        ja = f"交換申請を受け付けました。受付番号は {ticket_id} です。現在審査待ちです。交換の可否は審査後に決まります。"
        zh = f"换货申请已登记，工单号为 {ticket_id}。当前待人工审核，换货结果以审核为准。"
        return Decision(
            action="submit",
            reply=ja if ctx.lang == "ja" else zh,
            note=zh,
            context=ctx,
            events=calls,
            sources=[self.catalog.exchange, self.catalog.verification],
        )
