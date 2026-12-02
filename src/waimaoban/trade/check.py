"""单证字段抽取与跨单证勾稽。规则来自数据文件，不对接报关系统。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from waimaoban.errors import ConfigError

DISCLAIMER = "本结果由 AI 生成，仅供参考，正式对外单据以人工复核为准"
_RULES = (
    Path(__file__).resolve().parents[1]
    / "skills"
    / "trade"
    / "doc-check"
    / "rules"
    / "ucp600_checks.json"
)
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_ALIASES = {
    "金额": "amount",
    "单价": "unit_price",
    "数量": "quantity",
    "毛重": "gross_weight",
    "净重": "net_weight",
    "日期": "date",
    "唛头": "marks",
    "单据编号": "doc_no",
    "当事人": "parties",
    "装运期": "ship_deadline",
    "交单期": "presentation_days",
    "有效期": "expiry",
    "溢短装": "tolerance",
}
_KIND = {
    "信用证": "lc",
    "商业发票": "invoice",
    "发票": "invoice",
    "装箱单": "packing",
    "提单": "bl",
    "产地证": "origin",
    "保险单": "insurance",
}


@dataclass(frozen=True)
class TradeDocument:
    kind: str
    name: str
    text: str


@dataclass(frozen=True)
class Finding:
    code: str
    severity: str
    source: str
    clause: str
    message: str
    suggestion: str

    def as_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "source": self.source,
            "clause": self.clause,
            "message": self.message,
            "suggestion": self.suggestion,
        }


def load_rules() -> list[dict[str, str]]:
    try:
        loaded = json.loads(_RULES.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError("单证规则库无法读取") from exc
    if not isinstance(loaded, list):
        raise ConfigError("单证规则库无法读取")
    rules: list[dict[str, str]] = []
    for item in loaded:
        if not isinstance(item, dict):
            raise ConfigError("单证规则库无法读取")
        rules.append({str(key): str(value) for key, value in item.items()})
    return rules


def parse_document(kind: str, name: str, text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    detected = kind
    for raw in text.splitlines():
        line = raw.strip()
        if not line or "：" not in line and ":" not in line:
            continue
        label, _, value = line.replace("：", ":", 1).partition(":")
        key = _ALIASES.get(label.strip())
        if label.strip() == "单据类型":
            detected = _KIND.get(value.strip(), detected)
            continue
        if key and value.strip():
            fields[key] = value.strip()
    fields["kind"] = detected or kind
    fields["name"] = name
    return fields


def check_documents(documents: list[TradeDocument]) -> dict[str, object]:
    rules = {item["id"]: item for item in load_rules() if item.get("id")}
    parsed = [parse_document(item.kind, item.name, item.text) for item in documents]
    by_kind: dict[str, dict[str, str]] = {}
    for item in parsed:
        by_kind.setdefault(str(item.get("kind")), item)
    findings = [
        _render(rules[code], source, message)
        for code, source, message in _issues(by_kind)
        if code in rules
    ]
    return {
        "disclaimer": DISCLAIMER,
        "documents": parsed,
        "findings": [item.as_dict() for item in findings],
    }


def _issues(docs: dict[str, dict[str, str]]) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    invoice = docs.get("invoice", {})
    amount = _num(invoice.get("amount", ""))
    unit = _num(invoice.get("unit_price", ""))
    qty = _num(invoice.get("quantity", ""))
    if amount is not None and unit is not None and qty is not None:
        expected = round(unit * qty, 2)
        if abs(expected - amount) > 0.01:
            found.append(
                (
                    "amount_math",
                    invoice.get("name", "商业发票"),
                    f"单价乘数量为 {expected}，金额写的是 {amount}",
                )
            )
    amounts = {
        label: _num(docs.get(kind, {}).get("amount", ""))
        for kind, label in (("lc", "信用证"), ("invoice", "商业发票"), ("bl", "提单"))
    }
    present = {label: value for label, value in amounts.items() if value is not None}
    if len({value for value in present.values()}) > 1:
        detail = "、".join(f"{label}{value}" for label, value in present.items())
        found.append(("amount_match", "信用证—发票—提单", detail))
    for kind, label in (("invoice", "商业发票"), ("packing", "装箱单"), ("bl", "提单")):
        doc = docs.get(kind, {})
        gross = _num(doc.get("gross_weight", ""))
        net = _num(doc.get("net_weight", ""))
        if gross is not None and net is not None and net > gross:
            found.append(("weight_logic", doc.get("name", label), f"净重 {net} 大于毛重 {gross}"))
    weights = []
    for kind, label in (("invoice", "商业发票"), ("packing", "装箱单"), ("bl", "提单")):
        doc = docs.get(kind, {})
        gross = _num(doc.get("gross_weight", ""))
        net = _num(doc.get("net_weight", ""))
        if gross is not None or net is not None:
            weights.append((label, gross, net))
    if len(weights) >= 2:
        grosses = {item[1] for item in weights if item[1] is not None}
        nets = {item[2] for item in weights if item[2] is not None}
        if len(grosses) > 1 or len(nets) > 1:
            found.append(("weight_match", "装箱单—提单", "各单证重量不一致"))
    invoice_day = _day(invoice.get("date", ""))
    bl_day = _day(docs.get("bl", {}).get("date", ""))
    if invoice_day and bl_day and bl_day < invoice_day:
        found.append(
            ("date_bl_invoice", docs.get("bl", {}).get("name", "提单"), "提单日早于发票日")
        )
    deadline = _day(docs.get("lc", {}).get("ship_deadline", ""))
    if bl_day and deadline and bl_day > deadline:
        found.append(("date_shipment", "提单", "提单日晚于装运期"))
    tolerance = _num(invoice.get("tolerance", "")) or _num(docs.get("lc", {}).get("tolerance", ""))
    lc_amount = _num(docs.get("lc", {}).get("amount", ""))
    if tolerance is not None and amount is not None and lc_amount not in {None, 0}:
        gap = abs(amount - lc_amount) / lc_amount * 100
        if gap > tolerance:
            found.append(("tolerance", "商业发票", f"偏离 {gap:.2f}%，允许 {tolerance}%"))
    return found


def _render(rule: dict[str, str], source: str, message: str) -> Finding:
    severity = rule.get("severity", "warn")
    if severity not in {"reject", "warn"}:
        severity = "warn"
    return Finding(
        code=rule.get("id", ""),
        severity=severity,
        source=source,
        clause=rule.get("clause", ""),
        message=message,
        suggestion=rule.get("suggestion", "请人工复核"),
    )


def _num(value: str) -> float | None:
    match = _NUMBER.search(value.replace(",", ""))
    if match is None:
        return None
    return float(match.group(0))


def _day(value: str) -> date | None:
    match = _DATE.search(value)
    if match is None:
        return None
    try:
        return date.fromisoformat(match.group(0))
    except ValueError:
        return None
