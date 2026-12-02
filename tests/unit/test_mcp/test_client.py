"""MCP 工具名、重试间隔和结果文本。"""

from __future__ import annotations

from types import SimpleNamespace

from waimaoban.mcp.client import public_tool_name, render_tool_result, retry_delay
from waimaoban.mcp.registry import CALL_TIMEOUT_SECONDS


def test_public_name_is_stable_and_safe() -> None:
    name = public_tool_name("1234abcd-eeee-ffff-0000-111111111111", "echo text")
    assert name.startswith("mcp_1234abcd_")
    assert " " not in name
    assert name.endswith("echo_text")


def test_call_timeout_is_thirty_seconds() -> None:
    assert CALL_TIMEOUT_SECONDS == 30


def test_retry_stops_after_ten_failures() -> None:
    assert retry_delay(1) == 1
    assert retry_delay(2) == 2
    assert retry_delay(7) == 60
    assert retry_delay(9) == 60
    assert retry_delay(10) is None


def test_render_tool_result_prefers_text() -> None:
    result = SimpleNamespace(
        is_error=False,
        content=[SimpleNamespace(text="已收到：上海")],
        structured_content={"result": "已收到：上海"},
    )
    assert render_tool_result(result) == "已收到：上海"
    failed = SimpleNamespace(is_error=True, content=[], structured_content=None)
    assert render_tool_result(failed) == "MCP 工具执行失败"
