"""FakeProvider 按脚本回放流式事件。"""

from __future__ import annotations

import pytest

from waimaoban.llm import FakeProvider, LLMMessage, StreamEvent, ToolSpec, Usage


@pytest.mark.asyncio
async def test_fake_provider_replays_script() -> None:
    script = [
        StreamEvent.token("信用证"),
        StreamEvent.with_tool_calls([]),
        StreamEvent.done(Usage(input_tokens=2, output_tokens=1)),
    ]
    provider = FakeProvider(script)
    tool = ToolSpec(name="lookup", description="查询", parameters={"type": "object"})
    events = [
        event
        async for event in provider.stream(
            [LLMMessage(role="user", content="核对金额")],
            [tool],
            "fake-model",
            max_tokens=1,
        )
    ]
    assert events == script
    assert len(provider.calls) == 1
    assert provider.calls[0].model == "fake-model"
    assert provider.calls[0].max_tokens == 1
    assert provider.calls[0].tools[0].name == "lookup"

    response = await provider.call(
        [LLMMessage(role="user", content="再来一次")],
        [],
        "fake-model",
    )
    assert response.text == "信用证"
    assert response.usage.output_tokens == 1
