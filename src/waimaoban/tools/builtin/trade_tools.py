"""外贸技能对应的内置工具。报价越线时标记为危险工具，先审批再执行。"""

from __future__ import annotations

from typing import Any

from waimaoban.errors import ConfigError
from waimaoban.llm import ToolSpec
from waimaoban.tools.registry import ToolContext, ToolRegistry
from waimaoban.trade.check import DISCLAIMER, TradeDocument, check_documents
from waimaoban.trade.reference import (
    assess_quote,
    format_rates,
    lookup_hs,
    lookup_incoterms,
    middle_rates,
)

_OBJECT = {"type": "object", "properties": {}}


def register_trade_tools(registry: ToolRegistry) -> None:
    registry.register(
        "trade_doc_check",
        ToolSpec(
            name="trade_doc_check", description="勾稽一组单证并返回差异", parameters=_docs_schema()
        ),
        _doc_check,
    )
    registry.register(
        "fx_rate",
        ToolSpec(name="fx_rate", description="查看主要货币中间价", parameters=_OBJECT),
        _fx,
    )
    registry.register(
        "hs_lookup",
        ToolSpec(
            name="hs_lookup",
            description="查询离线 HS 编码表",
            parameters={"type": "object", "properties": {"query": {"type": "string"}}},
        ),
        _hs,
    )
    registry.register(
        "incoterms_lookup",
        ToolSpec(
            name="incoterms_lookup",
            description="查询 Incoterms 2020",
            parameters={"type": "object", "properties": {"term": {"type": "string"}}},
        ),
        _terms,
    )
    registry.register(
        "quote_issue",
        ToolSpec(
            name="quote_issue",
            description="按报价底线检查报价，低于底线时需要批准",
            parameters={
                "type": "object",
                "properties": {"price": {"type": "number"}, "floor": {"type": "number"}},
            },
        ),
        _quote,
        dangerous=True,
    )


async def _doc_check(_context: ToolContext, args: dict[str, Any]) -> str:
    raw = args.get("documents")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("请提供要勾稽的单证")
    documents: list[TradeDocument] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        documents.append(
            TradeDocument(
                kind=str(item.get("kind") or ""),
                name=str(item.get("name") or ""),
                text=str(item.get("text") or ""),
            )
        )
    result = check_documents(documents)
    return str(result["disclaimer"]) + "\n" + str(result["findings"])


async def _fx(_context: ToolContext, _args: dict[str, Any]) -> str:
    return format_rates(await middle_rates())


async def _hs(_context: ToolContext, args: dict[str, Any]) -> str:
    found = lookup_hs(str(args.get("query") or ""))
    if not found:
        return "离线编码表里没有这条记录，请不要编造税号。"
    return "\n".join(f"{item['code']} {item['name']}" for item in found)


async def _terms(_context: ToolContext, args: dict[str, Any]) -> str:
    found = lookup_incoterms(str(args.get("term") or ""))
    return f"{found['term']}：{found['summary']}{found['disclaimer']}"


async def _quote(_context: ToolContext, args: dict[str, Any]) -> str:
    price = _number(args.get("price"), "报价")
    floor = _number(args.get("floor"), "底线")
    decision = assess_quote(price, floor)
    if decision["over"]:
        return f"报价 {price} 低于底线 {floor}。已越线，需人工确认。{DISCLAIMER}"
    return f"报价 {price} 未低于底线 {floor}。{DISCLAIMER}"


def _number(value: object, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ConfigError(f"请填写{label}")
    return float(value)


def _docs_schema() -> dict[str, object]:
    return {
        "type": "object",
        "properties": {
            "documents": {
                "type": "array",
                "items": {"type": "object"},
            }
        },
    }
