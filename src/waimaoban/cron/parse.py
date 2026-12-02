"""把自然语言收成 5 段 cron，并计算下一次执行时间。"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger

from waimaoban.errors import ConfigError
from waimaoban.llm import LLMMessage, LLMRunner

SHANGHAI = ZoneInfo("Asia/Shanghai")

_PARSE_HINT = (
    "只输出一个 JSON 对象，不要写其他文字。字段："
    "expr 为 5 段 cron（分 时 日 月 周），周几按 0=周一到 6=周日；"
    "name 为不超过 20 字的任务名；"
    "prompt 为到点后交给专家的任务说明，保留要做的事，不要写时间；"
    "explanation 用简体中文说明何时执行。"
    "无法确定时间时 expr 用空字符串。"
)


def next_run_at(expr: str, now: datetime) -> str:
    trigger = _trigger(expr)
    moment = now if now.tzinfo is not None else now.replace(tzinfo=SHANGHAI)
    nxt = trigger.get_next_fire_time(None, moment.astimezone(SHANGHAI))
    if nxt is None:
        return ""
    return str(nxt.isoformat())


def ensure_expr(expr: str) -> str:
    text = " ".join(expr.split())
    try:
        _trigger(text)
    except ValueError as exc:
        raise ConfigError("cron 表达式无效，请写成 5 段，例如 0 8 * * *") from exc
    return text


async def parse_natural(runner: LLMRunner, model_id: str, text: str) -> dict[str, str]:
    wording = text.strip()
    if not wording:
        raise ConfigError("请填写想在什么时候做什么")
    response = await runner.call(
        model_id,
        [
            LLMMessage(role="system", content=_PARSE_HINT),
            LLMMessage(role="user", content=wording),
        ],
        [],
    )
    payload = _read_json(response.text)
    expr = str(payload.get("expr", "")).strip()
    if not expr:
        raise ConfigError("没能理解这个时间，请换成「每天早上 8 点」这样的说法")
    try:
        expr = ensure_expr(expr)
    except ConfigError as exc:
        raise ConfigError("没能理解这个时间，请换成「每天早上 8 点」这样的说法") from exc
    name = str(payload.get("name", "")).strip() or wording[:20]
    prompt = str(payload.get("prompt", "")).strip() or wording
    explanation = str(payload.get("explanation", "")).strip() or "已按这句话安排执行时间"
    return {
        "expr": expr,
        "name": name[:40],
        "prompt": prompt[:2000],
        "explanation": explanation[:200],
    }


def _trigger(expr: str) -> CronTrigger:
    return CronTrigger.from_crontab(expr, timezone=SHANGHAI)


def _read_json(text: str) -> dict[str, object]:
    raw = text.strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ConfigError("没能理解这个时间，请换成「每天早上 8 点」这样的说法")
    try:
        payload = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ConfigError("没能理解这个时间，请换成「每天早上 8 点」这样的说法") from exc
    if not isinstance(payload, dict):
        raise ConfigError("没能理解这个时间，请换成「每天早上 8 点」这样的说法")
    return payload
