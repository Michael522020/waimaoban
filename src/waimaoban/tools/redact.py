"""发往云端模型前去掉手机号和身份证号。审计只记条数。"""

from __future__ import annotations

import re

from waimaoban.llm.base import LLMMessage

_PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
_ID_CARD = re.compile(
    r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"
)
_PHONE_MARK = "【手机号已脱敏】"
_ID_MARK = "【证件号已脱敏】"


def redact_text(text: str) -> tuple[str, int]:
    count = 0

    def phone(_match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return _PHONE_MARK

    def card(_match: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return _ID_MARK

    cleaned = _ID_CARD.sub(card, text)
    cleaned = _PHONE.sub(phone, cleaned)
    return cleaned, count


def redact_messages(
    messages: list[LLMMessage] | tuple[LLMMessage, ...],
) -> tuple[list[LLMMessage], int]:
    total = 0
    cleaned: list[LLMMessage] = []
    for item in messages:
        content, count = redact_text(item.content)
        total += count
        cleaned.append(
            LLMMessage(
                role=item.role,
                content=content,
                tool_call_id=item.tool_call_id,
                name=item.name,
                tool_calls=item.tool_calls,
            )
        )
    return cleaned, total
