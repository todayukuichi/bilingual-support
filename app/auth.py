"""Demo sign-in uses an opaque, revocable server-side session, not an account cookie."""

import hashlib
import secrets
import time

from fastapi import Request, Response
from sqlalchemy import delete

from .settings import ACCOUNTS, COOKIE, SESSION_TTL
from .storage import Database, LoginSession
from .tools import Problem


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _database(request: Request) -> Database:
    return request.app.state.database


def current_account(request: Request) -> str:
    token = request.cookies.get(COOKIE)
    if token:
        with _database(request).read() as db:
            record = db.get(LoginSession, _digest(token))
            if record and record.owner in ACCOUNTS and record.expires > int(time.time()):
                hint = request.headers.get("x-koto-account")
                if hint and hint != record.owner:
                    raise Problem(401, "session_changed", "账号已切换，请重新载入工作台。")
                return record.owner
    raise Problem(401, "unauthenticated", "请先登录演示账号。")


def sign_in(request: Request, response: Response, owner: str):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    old_key = _digest(request.cookies.get(COOKIE, ""))
    with _database(request).write() as db:
        db.execute(
            delete(LoginSession).where(
                (LoginSession.expires <= now) | (LoginSession.token_hash == old_key)
            )
        )
        db.add(LoginSession(token_hash=_digest(token), owner=owner, expires=now + SESSION_TTL))
    response.set_cookie(
        COOKIE,
        token,
        httponly=True,
        samesite="strict",
        max_age=SESSION_TTL,
        secure=request.url.scheme == "https",
        path="/",
    )


def sign_out(request: Request, response: Response):
    with _database(request).write() as db:
        db.execute(
            delete(LoginSession).where(
                LoginSession.token_hash == _digest(request.cookies.get(COOKIE, ""))
            )
        )
    response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict")
