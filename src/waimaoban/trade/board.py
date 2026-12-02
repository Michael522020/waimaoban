"""询盘五态看板。只汇总已有记录，不外发、不编造客户背景。"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from waimaoban.errors import ConfigError

STAGES = ("待处理", "处理中", "已报价", "已成交", "已流失")
_LIMITS = {"客户名称": 80, "国家": 40, "来源": 40, "业务员": 40, "摘要": 500}


def clean_field(value: str, label: str) -> str:
    text = value.strip()
    limit = _LIMITS[label]
    if len(text) > limit:
        raise ConfigError(f"{label}过长")
    return text


def require_company(value: str) -> str:
    company = clean_field(value, "客户名称")
    if not company:
        raise ConfigError("请填写客户名称")
    return company


def require_status(value: str) -> str:
    status = value.strip()
    if status not in STAGES:
        raise ConfigError("询盘状态只能是待处理、处理中、已报价、已成交或已流失")
    return status


def funnel(rows: Sequence[Mapping[str, object]]) -> dict[str, object]:
    """按五态计数，并按业务员、来源、国家拆开。空字段记为未填写。"""
    return {
        "columns": [{"status": stage, "count": _count(rows, stage)} for stage in STAGES],
        "by_salesperson": _group(rows, "salesperson"),
        "by_source": _group(rows, "source"),
        "by_country": _group(rows, "country"),
    }


def _field(row: Mapping[str, object], key: str) -> str:
    value = row.get(key, "")
    if not isinstance(value, str):
        return ""
    return value.strip()


def _count(rows: Sequence[Mapping[str, object]], stage: str) -> int:
    return sum(1 for row in rows if _field(row, "status") == stage)


def _group(rows: Sequence[Mapping[str, object]], key: str) -> list[dict[str, object]]:
    names: list[str] = []
    for row in rows:
        name = _field(row, key) or "未填写"
        if name not in names:
            names.append(name)
    grouped: list[dict[str, object]] = []
    for name in names:
        matched = [row for row in rows if (_field(row, key) or "未填写") == name]
        counts = {stage: _count(matched, stage) for stage in STAGES}
        grouped.append({"name": name, "total": len(matched), "counts": counts})
    return grouped
