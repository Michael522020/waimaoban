"""Ollama 流式响应与不支持工具时的失败关闭。"""

from __future__ import annotations

import json

import httpx
import pytest

from waimaoban.llm import LLMMessage, LLMProtocolError, ToolSpec
from waimaoban.llm.providers import OllamaProvider


@pytest.mark.asyncio
async def test_ollama_streams_text_and_usage() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        body = json.loads(request.content.decode())
        assert body["model"] == "qwen"
        assert body["options"]["num_predict"] == 1
        lines = [
            {"message": {"role": "assistant", "content": "好"}, "done": False},
            {
                "message": {"role": "assistant", "content": ""},
                "done": True,
                "prompt_eval_count": 4,
                "eval_count": 1,
            },
        ]
        text = "\n".join(json.dumps(item, ensure_ascii=False) for item in lines) + "\n"
        return httpx.Response(200, text=text)

    provider = OllamaProvider(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    response = await provider.call(
        [LLMMessage(role="user", content="ping")],
        [],
        "qwen",
        max_tokens=1,
    )
    assert response.text == "好"
    assert response.usage.input_tokens == 4
    assert response.usage.output_tokens == 1


@pytest.mark.asyncio
async def test_ollama_tool_unsupported_is_protocol_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert body["tools"]
        return httpx.Response(400, json={"error": "model does not support tools"})

    provider = OllamaProvider(client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with pytest.raises(LLMProtocolError) as caught:
        await provider.call(
            [LLMMessage(role="user", content="调用工具")],
            [ToolSpec(name="lookup", description="查询", parameters={})],
            "qwen",
        )
    assert "不支持工具调用" in caught.value.message
    assert "does not support" not in caught.value.message
