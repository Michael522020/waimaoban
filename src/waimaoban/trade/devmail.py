"""开发信生成、检查与排期逻辑。

对应 FR-20〔PRD〕。三条硬约束：
1. **未填充的占位符不得进入最终稿**；
2. **高风险措辞必须提示**（不自动阻断，但需人工确认）；
3. **同一联系人跨序列去重**，且单日与单客户发送量有上限。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

#: 模板中的占位符。
PLACEHOLDER_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}")

#: 高退信风险的措辞（命中即提示人工确认）。
RISK_PHRASES: tuple[tuple[str, str], ...] = (
    ("free", "「free」容易触发退信，建议改为「complimentary sample」或说明具体条件"),
    ("best price", "「best price」属于绝对化表述，部分邮件服务商与平台会判为垃圾邮件"),
    ("cheapest", "「cheapest」是典型高风险词，建议换成具体价格区间"),
    ("100% guarantee", "「100% guarantee」容易引发对方对承诺有效性的质疑"),
    ("dear sir/madam", "「dear sir/madam」显得群发，建议换成具体的称呼变量"),
    ("no.1", "「No.1」属于绝对化用语，部分国家广告法与平台规则不允许"),
    ("risk-free", "「risk-free」在部分国家属于绝对化承诺，慎用"),
)

#: 单日发送上限。
DAILY_SEND_LIMIT = 50

#: 单个联系人的发送频次上限。
PER_CONTACT_LIMIT = 3

#: 每日发送时间窗口（当地时间的小时区间，避开凌晨）。
SEND_HOUR_START = 9
SEND_HOUR_END = 17

#: 避开周末（周六、周日）。
AVOID_WEEKDAYS = (5, 6)


@dataclass(frozen=True)
class DraftCheck:
    """开发信草稿的检查结果。"""

    missing_fields: tuple[str, ...]
    risk_flags: tuple[str, ...]

    @property
    def blocked(self) -> bool:
        """有未填占位符时不得发送。"""
        return bool(self.missing_fields)


@dataclass(frozen=True)
class SendSlot:
    """建议发送时间。"""

    iso: str
    local_hour: int
    moved_reason: str = ""


def find_placeholders(template: str) -> tuple[str, ...]:
    """找出模板里出现的占位符（去重且保持顺序）。"""
    seen: list[str] = []
    for key in PLACEHOLDER_PATTERN.findall(template):
        if key not in seen:
            seen.append(key)
    return tuple(seen)


def fill_placeholders(template: str, values: dict[str, str]) -> tuple[str, tuple[str, ...]]:
    """填充占位符，返回（正文，仍缺失的占位符）。"""
    missing: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1)
        value = values.get(key, "").strip()
        if not value:
            if key not in missing:
                missing.append(key)
            return match.group(0)
        return value

    return PLACEHOLDER_PATTERN.sub(_replace, template), tuple(missing)


def detect_risk_phrases(text: str) -> tuple[str, ...]:
    """检测高退信风险措辞。"""
    lowered = text.lower()
    flags: list[str] = []
    for phrase, reason in RISK_PHRASES:
        if phrase in lowered:
            flags.append(f"{phrase}：{reason}")
    return tuple(flags)


def check_draft(subject: str, body: str, values: dict[str, str]) -> DraftCheck:
    """检查草稿：占位符是否填全、是否含风险措辞。"""
    merged = f"{subject}\n{body}"
    _, missing = fill_placeholders(merged, values)
    return DraftCheck(missing_fields=missing, risk_flags=detect_risk_phrases(merged))


def suggest_send_slot(
    timezone_name: str,
    *,
    now: datetime | None = None,
    days_ahead: int = 0,
) -> SendSlot:
    """按客户所在时区建议发送时间。

    规则：落在当地时间 9:00–17:00 之间；避开周末；都不满足时顺延到下一个工作日 9:00。
    """
    current = now or datetime.now(UTC)
    try:
        tz = timezone(timedelta(hours=0), name=timezone_name)
        offset = _offset_for(timezone_name)
        tz = timezone(timedelta(hours=offset), name=timezone_name)
    except (ValueError, KeyError):
        offset = 0
        tz = timezone(timedelta(hours=0), name=timezone_name)

    local = (current + timedelta(hours=offset)).astimezone(tz)
    target = local + timedelta(days=days_ahead)
    reason = ""

    if target.weekday() in AVOID_WEEKDAYS:
        target = (target + timedelta(days=1)).replace(hour=SEND_HOUR_START, minute=0)
        reason = "目标日是周末，已顺延到下一个工作日"
    if target.hour < SEND_HOUR_START:
        target = target.replace(hour=SEND_HOUR_START, minute=0)
        reason = reason or "原时间早于当地 9 点，已顺延到当地上班时段"
    elif target.hour >= SEND_HOUR_END:
        target = (target + timedelta(days=1)).replace(hour=SEND_HOUR_START, minute=0)
        reason = reason or "原时间晚于当地 17 点，已顺延到次日上班时段"
        while target.weekday() in AVOID_WEEKDAYS:
            target = (target + timedelta(days=1)).replace(hour=SEND_HOUR_START, minute=0)
            reason = "已顺延到下一个工作日上班时段"

    return SendSlot(
        iso=target.astimezone(UTC).isoformat(),
        local_hour=target.hour,
        moved_reason=reason,
    )


def _offset_for(timezone_name: str) -> int:
    """按固定偏移表解析时区（避免引入额外依赖）。"""
    table = {
        "UTC": 0,
        "Europe/London": 0,
        "Europe/Berlin": 1,
        "Europe/Paris": 1,
        "Europe/Madrid": 1,
        "Europe/Moscow": 3,
        "Asia/Shanghai": 8,
        "Asia/Hong_Kong": 8,
        "Asia/Singapore": 8,
        "Asia/Tokyo": 9,
        "Asia/Dubai": 4,
        "America/New_York": -5,
        "America/Chicago": -6,
        "America/Denver": -7,
        "America/Los_Angeles": -8,
        "Australia/Sydney": 10,
        "America/Sao_Paulo": -3,
    }
    return table.get(timezone_name, 0)


def summarize_effectiveness(sends: list[dict[str, object]]) -> dict[str, object]:
    """汇总开发信效果：发送量、打开率、回复率、退信率。"""
    total = len(sends)
    delivered = sum(1 for item in sends if item.get("delivered"))
    opened = sum(1 for item in sends if item.get("opened"))
    clicked = sum(1 for item in sends if item.get("clicked"))
    replied = sum(1 for item in sends if item.get("replied"))
    bounced = sum(1 for item in sends if item.get("bounced"))

    def _rate(numerator: int) -> float:
        return round(numerator / total * 100, 1) if total else 0.0

    advice: list[str] = []
    if total and _rate(opened) < 15:
        advice.append("首封打开率低于 15%，建议改写标题，把客户关心的词前置")
    if total and _rate(replied) < 3:
        advice.append("回复率偏低，建议补充更具体的价值点与低门槛的下一步（如索样）")
    if total and _rate(bounced) > 5:
        advice.append("退信率超过 5%，建议清理邮箱质量并降低发送频率")
    if not advice:
        advice.append("当前各项指标平稳，可继续按计划推进序列")

    return {
        "total": total,
        "delivered": delivered,
        "opened": opened,
        "clicked": clicked,
        "replied": replied,
        "bounced": bounced,
        "open_rate": _rate(opened),
        "reply_rate": _rate(replied),
        "bounce_rate": _rate(bounced),
        "advice": advice,
    }
