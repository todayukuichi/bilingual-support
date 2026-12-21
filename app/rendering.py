"""Offline presentation of approved source sentences; never used for retrieval or routing."""

import re

from .contracts import Article, Context, Lang
from .phrases import translate


def _width(doc: Article, lang: Lang, requested: int | None) -> str | None:
    positive, _, negative = doc.text.partition("。")
    if not re.search("使用|使えます", positive) or not re.search(
        "不适用|対応していません", negative
    ):
        return None
    pattern = r"(\d+)\s*(?:毫米|mm)"
    supported = re.findall(pattern, positive)
    unsupported = re.findall(pattern, negative)
    if not supported or not unsupported:
        return None
    if requested is not None:
        if str(requested) not in supported + unsupported:
            return None
        ok = str(requested) in supported
        if lang == "ja":
            return f"{doc.model} では {requested} mm のラベルは{'ご利用いただけます' if ok else 'ご利用いただけません'}。"
        return f"{doc.model} {'支持' if ok else '不支持'} {requested} 毫米标签卷。"
    if lang == doc.language:
        return doc.text
    if lang == "ja":
        return f"{doc.model} は {' mm と '.join(supported)} mm のラベルに対応しています。{' mm、'.join(unsupported)} mm には対応していません。"
    return f"{doc.model} 支持 {' 毫米和 '.join(supported)} 毫米标签卷，不支持 {'、'.join(unsupported)} 毫米标签卷。"


def render_article(doc: Article, ctx: Context, lang: Lang) -> str | None:
    if ctx.topic == "width":
        widths = [ctx.width_mm, *ctx.other_widths_mm]
        parts = [_width(doc, lang, value) for value in widths]
        if None in parts:
            return None
        return "\n".join(part for part in parts if part is not None)
    if lang == doc.language:
        return doc.text
    return translate(doc)


def render_all(docs: list[Article], ctx: Context, lang: Lang) -> str | None:
    parts = [render_article(doc, ctx, lang) for doc in docs]
    if not parts or None in parts:
        return None
    return "\n".join(part for part in parts if part is not None)
