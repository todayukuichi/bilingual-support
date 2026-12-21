"""FastAPI application factory. Tests run the same app with isolated files and services."""

import logging
from contextlib import asynccontextmanager
from time import perf_counter
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import IntegrityError, OperationalError

from . import records
from .assistant import Assistant, Planner
from .auth import current_account, sign_in, sign_out
from .contracts import Ask, ChangeConversation, Confirm, Login, OrderQuery
from .knowledge import Catalog, LocalRetriever, RemoteRetriever, Retriever
from .service import SupportService
from .settings import STATIC, Settings
from .storage import Conversation, Database, Ticket, uid
from .streaming import ask_stream
from .tools import OrderService, Problem, elapsed, get_order

Owner = Annotated[str, Depends(current_account)]
logger = logging.getLogger("uvicorn.error")


def create_app(
    settings: Settings | None = None,
    *,
    orders: OrderService | None = None,
    planner: Planner | None = None,
    retriever: Retriever | None = None,
) -> FastAPI:
    cfg = settings or Settings.load()
    database = Database(cfg.db_path)
    catalog = Catalog()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        database.initialize()
        try:
            with httpx.Client(
                timeout=cfg.timeout, trust_env=False, follow_redirects=False
            ) as client:
                search = retriever or (
                    RemoteRetriever(catalog, cfg.retrieve_url, client)
                    if cfg.retrieve_url
                    else LocalRetriever(catalog)
                )
                agent = planner
                if cfg.mode == "live" and not agent:
                    from .live import ChatPlanner

                    agent = ChatPlanner(cfg, client)
                service = SupportService(
                    database,
                    Assistant(catalog, search, agent),
                    orders or OrderService(),
                    "live" if cfg.external else "offline",
                )
                app.state.service = service
                if cfg.demo and not cfg.external:
                    service.seed_demo()
                yield
        finally:
            database.close()

    app = FastAPI(
        title="KotoDesk 双语客服", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.state.database = database

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        start = perf_counter()
        trace = request.state.trace = uid("tr")
        origin = request.headers.get("origin")
        unsafe = request.method in {"POST", "PUT", "PATCH", "DELETE"}
        if unsafe and (
            (origin and origin != str(request.base_url).rstrip("/"))
            or request.headers.get("sec-fetch-site") == "cross-site"
        ):
            response = JSONResponse(
                status_code=403, content={"detail": "仅接受同源请求。", "code": "origin"}
            )
        elif (
            unsafe
            and request.headers.get("content-type", "").split(";")[0].strip() != "application/json"
        ):
            response = JSONResponse(
                status_code=415, content={"detail": "请使用 JSON 请求。", "code": "json_only"}
            )
        else:
            response = await call_next(request)
        response.headers.update(
            {
                "X-Request-ID": trace,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Cache-Control": "no-store",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
                "Server-Timing": f"app;dur={elapsed(start)}",
            }
        )
        if response.status_code >= 400 and request.url.path != "/session":
            logger.info(
                "trace=%s %s %s status=%s elapsed_ms=%.3f",
                trace,
                request.method,
                getattr(request.scope.get("route"), "path", "unknown"),
                response.status_code,
                elapsed(start),
            )
        return response

    @app.exception_handler(Problem)
    async def business_failure(request: Request, exc: Problem):
        return JSONResponse(
            status_code=exc.status,
            content={
                "detail": exc.detail,
                "code": exc.code,
                "trace_id": request.state.trace,
            },
        )

    @app.exception_handler(RequestValidationError)
    async def bad_input(request: Request, _exc):
        return JSONResponse(
            status_code=422,
            content={
                "detail": "请求字段无效，请检查输入内容和长度。",
                "code": "invalid_input",
                "trace_id": request.state.trace,
            },
        )

    @app.exception_handler(IntegrityError)
    @app.exception_handler(OperationalError)
    async def database_error(request: Request, exc):
        logger.error("trace=%s db=%s", request.state.trace, type(exc).__name__)
        return JSONResponse(
            status_code=503,
            content={
                "detail": "暂时无法完成操作，请刷新核对后重试。",
                "code": "database_error",
                "trace_id": request.state.trace,
            },
        )

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    @app.get("/health")
    def health():
        return {
            "service": "kotodesk",
            "status": "ok",
            "mode": "live" if cfg.external else "offline",
            "planner": cfg.mode,
            "retriever": "remote" if cfg.retrieve_url else "local",
            "examples": cfg.demo and not cfg.external,
        }

    @app.post("/login")
    def login(body: Login, request: Request, response: Response):
        sign_in(request, response, body.account)
        return {"account": body.account}

    @app.post("/logout")
    def logout(request: Request, response: Response):
        sign_out(request, response)
        return {"ok": True}

    @app.get("/session")
    def session_info(request: Request):
        try:
            return {"account": current_account(request)}
        except Problem as exc:
            if exc.code == "unauthenticated":
                return {"account": None}
            raise

    @app.get("/knowledge")
    def knowledge(owner: Owner):
        return {"articles": catalog.docs, "models": catalog.models}

    @app.get("/conversations")
    def list_conversations(owner: Owner):
        with database.read() as db:
            return {"conversations": records.conversations(db, owner)}

    @app.get("/conversations/{conversation_id}")
    def get_history(conversation_id: str, owner: Owner):
        with database.read() as db:
            return records.history(db, owner, conversation_id)

    @app.patch("/conversations/{conversation_id}")
    def update_conversation(conversation_id: str, body: ChangeConversation, owner: Owner):
        with database.write() as db:
            chat = records.owned(db, Conversation, owner, conversation_id)
            if body.title is not None:
                chat.title, chat.custom_title = body.title.strip(), True
            if body.archived is not None:
                chat.archived = body.archived
            if body.pinned is not None:
                chat.pinned = body.pinned
            return records.conversation_info(chat)

    @app.post("/ask")
    def ask(body: Ask, request: Request, owner: Owner):
        return request.app.state.service.ask(owner, body, request.state.trace)

    @app.post("/ask/stream")
    def stream(body: Ask, request: Request, owner: Owner):
        return ask_stream(request.app.state.service, owner, body, request.state.trace)

    @app.get("/tickets")
    def list_tickets(owner: Owner):
        with database.read() as db:
            return records.tickets(db, owner)

    @app.post("/orders/lookup")
    def read_order(body: OrderQuery, request: Request, owner: Owner):
        started = perf_counter()
        with database.read() as db:
            result = get_order(request.app.state.service.orders, db, owner, body.order_id)
        with database.write() as db:
            records.audit(
                db,
                owner,
                request.state.trace,
                None,
                "lookup",
                elapsed(started),
                result.outcome,
                result.error,
                [result],
            )
        if result.outcome == "unverified":
            return {"status": "unverified", "message": "未能核对订单，请确认账号或订单号。"}
        if result.error:
            return {
                "status": "unavailable",
                "message": "暂时无法核对订单，请稍后重试或联系人工客服。",
            }
        return result.data

    @app.get("/tickets/{ticket_id}")
    def get_ticket(ticket_id: str, owner: Owner):
        with database.read() as db:
            return records.ticket_info(records.owned(db, Ticket, owner, ticket_id))

    @app.post("/tickets/{draft_id}/confirm")
    def confirm(draft_id: str, body: Confirm, request: Request, owner: Owner):
        return request.app.state.service.confirm(
            owner, draft_id, body.request_id, request.state.trace
        )

    @app.post("/tickets/{draft_id}/cancel")
    def cancel(draft_id: str, request: Request, owner: Owner):
        return request.app.state.service.cancel(owner, draft_id, request.state.trace)

    @app.get("/traces/{trace_id}")
    def trace(trace_id: str, owner: Owner):
        with database.read() as db:
            rows = records.trace_info(db, owner, trace_id)
            if not rows:
                raise Problem(404, "not_found", "未找到记录。")
            return {"trace_id": trace_id, "operations": rows}

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
