"""OpenAI 兼容接口的 SSE 与工具调用解析。"""

from __future__ import annotations

import json

import httpx
import pytest

from waimaoban.llm import LLMAuthError, LLMMessage, ToolSpec
from waimaoban.llm.providers import OpenAICompatibleProvider


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


@pytest.mark.asyncio
async def test_openai_sse_and_tool_calls() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://example.com/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer sk-test"
        body = json.loads(request.content.decode())
        assert body["model"] == "demo"
        assert body["stream"] is True
        assert body["max_tokens"] == 1
        assert body["tools"][0]["function"]["name"] == "lookup"
        chunks = [
            {"choices": [{"delta": {"content": "已"}}]},
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {"name": "lookup", "arguments": ""},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {"index": 0, "function": {"arguments": '{"q":"FOB"}'}}
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [{"delta": {}}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2},
            },
        ]
        text = "".join(f"data: {json.dumps(item, ensure_ascii=False)}\n\n" for item in chunks)
        text += "data: [DONE]\n\n"
        return httpx.Response(200, text=text)

    provider = OpenAICompatibleProvider(
        api_key="sk-test",
        base_url="https://example.com/v1",
        client=_client(httpx.MockTransport(handler)),
    )
    response = await provider.call(
        [LLMMessage(role="user", content="查一下")],
        [ToolSpec(name="lookup", description="查询", parameters={"type": "object"})],
        "demo",
        max_tokens=1,
    )
    assert response.text == "已"
    assert len(response.tool_calls) == 1
    assert response.tool_calls[0].name == "lookup"
    assert response.tool_calls[0].call_id == "call_1"
    assert response.tool_calls[0].args == {"q": "FOB"}
    assert response.usage.input_tokens == 3
    assert response.usage.output_tokens == 2


@pytest.mark.asyncio
async def test_openai_auth_error_hides_key() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "invalid api key sk-test"}})

    provider = OpenAICompatibleProvider(
        api_key="sk-test",
        base_url="https://example.com/v1",
        client=_client(httpx.MockTransport(handler)),
    )
    with pytest.raises(LLMAuthError) as caught:
        await provider.call([LLMMessage(role="user", content="hi")], [], "demo")
    assert caught.value.retryable is False
    assert "密钥" in caught.value.message
    assert "sk-test" not in caught.value.message
