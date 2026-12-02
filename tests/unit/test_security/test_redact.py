"""脱敏只替换号码，不保留原文。"""

from __future__ import annotations

from waimaoban.llm import LLMMessage
from waimaoban.tools.redact import redact_messages, redact_text


def test_phone_and_id_are_masked() -> None:
    text = "手机 13812345678 ，证件 110101199003078515 ，订单 10086"
    cleaned, count = redact_text(text)
    assert count == 2
    assert "13812345678" not in cleaned
    assert "110101199003078515" not in cleaned
    assert "10086" in cleaned
    assert "【手机号已脱敏】" in cleaned
    assert "【证件号已脱敏】" in cleaned


def test_messages_keep_roles() -> None:
    cleaned, count = redact_messages([LLMMessage(role="user", content="联系 13900001111")])
    assert count == 1
    assert cleaned[0].role == "user"
    assert "13900001111" not in cleaned[0].content
