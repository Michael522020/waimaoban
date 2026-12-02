"""汇率、HS 编码、贸易术语和报价底线。没有实时源时明确标注样例。"""

from __future__ import annotations

import csv
import json
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from waimaoban.errors import ConfigError
from waimaoban.trade.check import DISCLAIMER

_ROOT = Path(__file__).resolve().parents[1] / "skills" / "trade"
_FLOOR = re.compile(r"报价底线\s*[:：]\s*([0-9]+(?:\.[0-9]+)?)")
Fetch = Callable[[], Awaitable[list[dict[str, object]]]]


def load_sample_rates() -> dict[str, object]:
    payload = json.loads((_ROOT / "fx" / "sample.json").read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ConfigError("汇率样例无法读取")
    return payload


async def middle_rates(fetch: Fetch | None = None) -> dict[str, object]:
    if fetch is not None:
        try:
            rates = await fetch()
        except Exception as exc:
            sample = load_sample_rates()
            sample["error"] = "汇率数据源不可用，已改用内置样例"
            _ = exc
            return sample
        return {"note": "以下为数据源返回的中间价", "rates": rates, "sample": False}
    sample = load_sample_rates()
    sample["sample"] = True
    return sample


def format_rates(board: dict[str, object]) -> str:
    note = str(board.get("note") or "")
    rates = board.get("rates")
    lines = [note] if note else []
    if isinstance(rates, list):
        for item in rates:
            if not isinstance(item, dict):
                continue
            lines.append(f"{item.get('code')} 中间价 {item.get('middle')}")
    lines.append(DISCLAIMER)
    return "\n".join(line for line in lines if line)


def lookup_hs(query: str) -> list[dict[str, str]]:
    text = query.strip()
    if not text:
        raise ConfigError("请输入编码或商品名称")
    found: list[dict[str, str]] = []
    with (_ROOT / "hs" / "codes.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            code = row.get("code", "")
            name = row.get("name", "")
            if text in code or text in name:
                found.append({"code": code, "name": name})
    return found


def lookup_incoterms(term: str) -> dict[str, str]:
    key = term.strip().upper()
    payload = json.loads((_ROOT / "incoterms" / "terms.json").read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or key not in payload:
        raise ConfigError("没有这个贸易术语，请使用 Incoterms 2020 的标准缩写")
    summary = payload[key]
    if not isinstance(summary, str):
        raise ConfigError("贸易术语数据无效")
    return {"term": key, "summary": summary, "disclaimer": DISCLAIMER}


def find_floor(texts: list[str]) -> float | None:
    for text in texts:
        match = _FLOOR.search(text)
        if match is not None:
            return float(match.group(1))
    return None


def assess_quote(price: float, floor: float) -> dict[str, object]:
    if price < 0 or floor < 0:
        raise ConfigError("报价和底线不能为负数")
    over = price < floor
    warning = "已越线，需人工确认" if over else ""
    return {
        "price": price,
        "floor": floor,
        "over": over,
        "warning": warning,
        "disclaimer": DISCLAIMER,
    }
