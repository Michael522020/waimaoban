"""爆款雷达。公开源不可用时只标注缺失，不编造数字。"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO

DIMENSIONS = ("搜索量增量", "社媒讨论增速", "评论增速", "价格带分布")
MISSING_NOTE = "该维度数据缺失"
ALERT_RATIO = 0.5


@dataclass(frozen=True)
class Signal:
    dimension: str
    missing: bool
    value: float | None
    note: str

    def as_dict(self) -> dict[str, object]:
        return {
            "dimension": self.dimension,
            "missing": self.missing,
            "value": self.value,
            "note": self.note,
        }


def parse_signal_csv(payload: str) -> dict[str, float]:
    found: dict[str, float] = {}
    reader = csv.DictReader(StringIO(payload))
    for row in reader:
        dimension = (row.get("dimension") or "").strip()
        raw = (row.get("value") or "").strip()
        if dimension not in DIMENSIONS or not raw:
            continue
        found[dimension] = float(raw)
    return found


def build_signals(imported: dict[str, float]) -> list[Signal]:
    signals: list[Signal] = []
    for dimension in DIMENSIONS:
        if dimension in imported:
            signals.append(Signal(dimension, False, imported[dimension], "来自导入数据"))
        else:
            signals.append(Signal(dimension, True, None, MISSING_NOTE))
    return signals


def weekly_report(keyword: str, signals: list[Signal]) -> dict[str, object]:
    return {
        "keyword": keyword,
        "dimensions": [item.as_dict() for item in signals],
        "missing": [item.dimension for item in signals if item.missing],
        "disclaimer": "周报只整理已有数据。缺失维度没有数值，不能据此下备货结论。",
    }


def should_alert(previous: float | None, current: float | None) -> bool:
    if previous is None or current is None or previous == 0:
        return False
    return abs(current - previous) / abs(previous) > ALERT_RATIO
