"""A replaceable retrieval layer; only the local, versioned knowledge file is trusted."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import Article, Context
from .language import CONNECTION, WIDTH, WIDTH_WORDS, normalize
from .settings import DATA


class RetrievalError(Exception):
    pass


class Catalog:
    def __init__(self, path: Path = DATA / "knowledge.json"):
        items = json.loads(path.read_text(encoding="utf-8"))
        self.docs = [Article.model_validate(item) for item in items]
        self.by_id = {doc.id: doc for doc in self.docs}
        if len(self.by_id) != len(self.docs):
            raise ValueError("知识资料编号重复")
        self.models = sorted({doc.model for doc in self.docs if doc.model != "all"})
        self.exchange = self.by_id["S1"]
        self.insufficient = self.by_id["S2"]
        self.verification = self.by_id["S3"]


@dataclass(frozen=True)
class Hit:
    article: Article
    score: float


class Retriever(Protocol):
    def search(self, query: str, context: Context, top_k: int = 6) -> list[Hit]: ...


def concepts(text: str) -> set[str]:
    value = normalize(text)
    tags = set()
    if re.search(r"E[\s-]?04", value):
        tags.add("error")
    if CONNECTION.search(value):
        tags.add("connection")
    if WIDTH.search(value) or WIDTH_WORDS.search(value) or re.search("ラベルの幅|标签卷", value):
        tags.add("width")
    return tags


def topic_matches(article: Article, topic: str) -> bool:
    # "标签卷" in an E04 explanation must never outrank a width reference.
    return topic in concepts(article.title)


class LocalRetriever:
    def __init__(self, catalog: Catalog):
        self.catalog = catalog

    def search(self, query: str, context: Context, top_k: int = 6) -> list[Hit]:
        tags = concepts(query) | {context.topic}
        hits = []
        for doc in self.catalog.docs:
            if doc.model not in context.models:
                continue
            title_tags = concepts(doc.title)
            body_tags = concepts(doc.text)
            score = 6 * int(context.topic in title_tags)
            score += 2 * len(title_tags & tags) + len(body_tags & tags)
            if score:
                hits.append(Hit(doc, score))
        return sorted(hits, key=lambda hit: (-hit.score, hit.article.id))[:top_k]


class RemoteItem(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, strict=True)
    id: str
    title: str
    text: str
    version: str
    score: float


class RemoteResponse(BaseModel):
    hits: list[RemoteItem] = Field(max_length=50)


class RemoteRetriever:
    """Remote ranking is optional. Unknown, altered or out-of-scope content is never cited."""

    def __init__(self, catalog: Catalog, url: str, client: httpx.Client):
        self.catalog = catalog
        self.url = url
        self.client = client

    def search(self, query: str, context: Context, top_k: int = 6) -> list[Hit]:
        try:
            result = self.client.post(
                self.url,
                json={
                    "query": query,
                    "collection": "support",
                    "top_k": top_k,
                    "models": context.models,
                },
            )
            result.raise_for_status()
            response = RemoteResponse.model_validate_json(result.content)
        except (httpx.HTTPError, ValidationError) as exc:
            raise RetrievalError("retrieve_failed") from exc
        seen = set()
        hits: list[Hit] = []
        for item in response.hits[:top_k]:
            doc = self.catalog.by_id.get(item.id)
            if doc is None or doc.model not in context.models or doc.id in seen:
                continue
            if (doc.title, doc.text, doc.version) != (item.title, item.text, item.version):
                continue
            hits.append(Hit(doc, item.score))
            seen.add(doc.id)
        return hits


def select_sources(hits: list[Hit], context: Context) -> list[Article]:
    chosen = []
    for model in context.models:
        doc = next(
            (
                hit.article
                for hit in hits
                if hit.article.model == model and topic_matches(hit.article, context.topic)
            ),
            None,
        )
        if doc is None:
            return []  # Never give a partial comparison as a complete answer.
        chosen.append(doc)
    return chosen
