"""Public inputs are deliberately smaller than the state the application owns."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

type Lang = Literal["zh", "ja"]
type Topic = Literal[
    "error", "connection", "width", "order", "exchange", "exchange_review", "unsupported", "unknown"
]
type Action = Literal[
    "answer", "clarify", "status", "unverified", "draft", "submit", "handoff", "cancel"
]
type Account = Literal["u1", "u2"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Contract):
    account: Account


class OrderQuery(Contract):
    order_id: str = Field(pattern=r"^D[0-9]{1,16}$", description="模拟订单号，如 D731")


class Ask(Contract):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(default=None, pattern=r"^c_[a-f0-9]{24}$")
    client_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,80}$")

    @field_validator("message")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("请输入有效消息")
        return value  # Keep the exact original, including spaces and full-width punctuation.


class ChangeConversation(Contract):
    title: str | None = Field(default=None, min_length=1, max_length=48)
    pinned: bool | None = None
    archived: bool | None = None

    @model_validator(mode="after")
    def validate_change(self):
        if self.title is not None and not self.title.strip():
            raise ValueError("标题不能为空")
        if not any(v is not None for v in (self.title, self.pinned, self.archived)):
            raise ValueError("请选择要修改的内容")
        return self


class Confirm(Contract):
    request_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,80}$")


class Article(Contract):
    id: str
    model: str
    language: Lang
    version: str
    title: str
    text: str


class Context(Contract):
    lang: Lang = "zh"
    models: list[str] = Field(default_factory=list)
    topic: Topic = "unknown"
    order_id: str | None = None
    width_mm: int | None = None
    other_widths_mm: list[int] = Field(default_factory=list)
    awaiting: Literal["model", "order"] | None = None


class ToolEvent(Contract):
    name: Literal["get_order", "create_ticket"]
    outcome: str
    elapsed_ms: float
    data: dict[str, str | bool] = Field(default_factory=dict)
    error: str | None = None


class Decision(Contract):
    action: Action
    reply: str
    note: str
    context: Context
    sources: list[Article] = Field(default_factory=list)
    retrieved_ids: list[str] = Field(default_factory=list)
    events: list[ToolEvent] = Field(default_factory=list)
    error: str | None = None
    retryable: bool = False

    @property
    def source_ids(self) -> list[str]:
        return [doc.id for doc in self.sources]

    @property
    def tools(self) -> list[str]:
        return list(dict.fromkeys(e.name for e in self.events))
