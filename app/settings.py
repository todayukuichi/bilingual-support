"""Configuration is loaded once per app, never from request parameters."""

import os
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
STATIC = ROOT / "app" / "static"
ACCOUNTS = ("u1", "u2")
COOKIE = "koto_session"
SESSION_TTL = 7 * 86400


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    db: Path = ROOT / "var" / "koto.sqlite3"
    host: str = "127.0.0.1"
    port: int = Field(default=8101, ge=1, le=65535)
    demo: bool = True
    mode: Literal["offline", "live"] = "offline"
    chat_url: str = ""
    model: str = ""
    api_key: SecretStr = SecretStr("")
    retrieve_url: str = ""
    timeout: float = Field(default=8, ge=0.5, le=60)

    @property
    def external(self) -> bool:
        return self.mode == "live" or bool(self.retrieve_url)

    @property
    def db_path(self) -> Path:
        return self.db if self.db.is_absolute() else ROOT / self.db

    @model_validator(mode="after")
    def check_connections(self):
        if self.mode == "live" and not (
            self.api_key.get_secret_value() and self.chat_url and self.model
        ):
            raise ValueError("live 模式必须配置 KOTO_CHAT_URL、KOTO_MODEL 和 KOTO_API_KEY")
        for address in (self.chat_url, self.retrieve_url):
            if not address:
                continue
            try:
                url = urlsplit(address)
                _ = url.port
            except ValueError as exc:
                raise ValueError("外部接口地址或端口无效") from exc
            loopback = url.hostname in ("127.0.0.1", "localhost", "::1")
            if (
                not url.hostname
                or any(c.isspace() for c in address)
                or "\\" in address
                or url.username
                or url.password
                or url.fragment
                or url.query
                or (url.scheme != "https" and not (url.scheme == "http" and loopback))
            ):
                raise ValueError(
                    "外部接口须使用 HTTPS，仅本机回环地址可用 HTTP，禁止内嵌凭据或参数"
                )
        return self

    @classmethod
    def load(cls):
        env = {**dotenv_values(ROOT / ".env", encoding="utf-8-sig"), **os.environ}
        return cls.model_validate(
            {
                name: env[key]
                for name in cls.model_fields
                if (key := "KOTO_" + name.upper()) in env and env[key] not in (None, "")
            }
        )
