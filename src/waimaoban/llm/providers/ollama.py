"""本地 Ollama /api/chat 流式调用。"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from waimaoban.errors import LLMError
from waimaoban.llm.base import (
    LLMMessage,
    LLMProtocolError,
    LLMProvider,
    StreamEvent,
    ToolCall,
    ToolSpec,
    Usage,
)

logger = logging.getLogger("waimaoban.llm")

_DEFAULT_BASE = "http://127.0.0.1:11434"
# 连接 5 秒；读 180 秒（流式按相邻 chunk 间隔计，需容忍本地大模型冷启动加载）。
_TIMEOUT = httpx.Timeout(180.0, connect=5.0)


class OllamaProvider(LLMProvider):
    provider_name = "ollama"

    def __init__(
        self,
        *,
        base_url: str = _DEFAULT_BASE,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = (base_url or _DEFAULT_BASE).rstrip("/")
        self._client = client

    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        client = self._client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=_TIMEOUT)
        usage = Usage()
        tool_calls: list[ToolCall] = []
        try:
            async with client.stream(
                "POST",
                _chat_url(self._base_url),
                json=_payload(messages, tools, model, max_tokens),
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    _raise_status(response.status_code, bool(tools))
                async for line in response.aiter_lines():
                    text = line.strip()
                    if not text:
                        continue
                    try:
                        payload = json.loads(text)
                    except json.JSONDecodeError:
                        raise LLMProtocolError(
                            "本地模型返回了无法识别的响应",
                            provider=self.provider_name,
                        ) from None
                    if not isinstance(payload, dict):
                        raise LLMProtocolError(
                            "本地模型返回了无法识别的响应",
                            provider=self.provider_name,
                        )
                    message = payload.get("message") or {}
                    if isinstance(message, dict):
                        content = message.get("content")
                        if isinstance(content, str) and content:
                            yield StreamEvent.token(content)
                        tool_calls.extend(_tool_calls(message.get("tool_calls")))
                    if payload.get("done") is True:
                        usage = Usage(
                            input_tokens=_as_int(payload.get("prompt_eval_count")),
                            output_tokens=_as_int(payload.get("eval_count")),
                        )
            if tool_calls:
                yield StreamEvent.with_tool_calls(tool_calls)
            yield StreamEvent.done(usage)
        except httpx.HTTPError:
            logger.warning("连接模型服务失败：ollama")
            raise LLMError(
                "无法连接本地模型服务，请确认 Ollama 已启动",
                provider=self.provider_name,
                retryable=True,
            ) from None
        finally:
            if owns_client:
                await client.aclose()

    async def embed(self, texts: Sequence[str], model: str) -> list[list[float]]:
        client = self._client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=_TIMEOUT)
        try:
            response = await client.post(
                f"{self._base_url}/api/embed",
                json={"model": model, "input": list(texts)},
            )
            if response.status_code == 404:
                return await self._embed_legacy(client, texts, model)
            if response.status_code != 200:
                _raise_status(response.status_code, False)
            payload = response.json()
        except httpx.HTTPError:
            logger.warning("连接向量服务失败：ollama")
            raise LLMError(
                "无法连接本地模型服务，请确认 Ollama 已启动",
                provider=self.provider_name,
                retryable=True,
            ) from None
        finally:
            if owns_client:
                await client.aclose()
        return _embedding_matrix(payload, len(texts))

    async def _embed_legacy(
        self,
        client: httpx.AsyncClient,
        texts: Sequence[str],
        model: str,
    ) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            response = await client.post(
                f"{self._base_url}/api/embeddings",
                json={"model": model, "prompt": text},
            )
            if response.status_code != 200:
                _raise_status(response.status_code, False)
            payload = response.json()
            embedding = payload.get("embedding") if isinstance(payload, dict) else None
            if not isinstance(embedding, list):
                raise LLMProtocolError("向量化结果无法解析", provider=self.provider_name)
            vectors.append([float(value) for value in embedding])
        return vectors


def _embedding_matrix(payload: object, expected: int) -> list[list[float]]:
    if not isinstance(payload, dict):
        raise LLMProtocolError("本地模型返回了无法识别的响应", provider="ollama")
    raw = payload.get("embeddings")
    if not isinstance(raw, list) or len(raw) != expected:
        raise LLMProtocolError("向量化结果不完整", provider="ollama")
    vectors: list[list[float]] = []
    for item in raw:
        if not isinstance(item, list):
            raise LLMProtocolError("向量化结果无法解析", provider="ollama")
        vectors.append([float(value) for value in item])
    return vectors


def _chat_url(base_url: str) -> str:
    if base_url.endswith("/api/chat"):
        return base_url
    return f"{base_url}/api/chat"


def _payload(
    messages: Sequence[LLMMessage],
    tools: Sequence[ToolSpec],
    model: str,
    max_tokens: int | None,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "messages": [_wire_message(item) for item in messages],
        "stream": True,
    }
    if tools:
        body["tools"] = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]
    if max_tokens is not None:
        body["options"] = {"num_predict": max_tokens}
    return body


def _wire_message(item: LLMMessage) -> dict[str, Any]:
    body: dict[str, Any] = {"role": item.role, "content": item.content}
    if item.role == "tool" and item.name:
        body["name"] = item.name
    if item.tool_calls:
        body["tool_calls"] = [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": call.args,
                },
            }
            for call in item.tool_calls
        ]
    return body


def _raise_status(status_code: int, tools_requested: bool) -> None:
    logger.warning("模型服务返回错误状态：ollama %s", status_code)
    if tools_requested and status_code in {400, 404, 500}:
        raise LLMProtocolError(
            "当前本地模型不支持工具调用，请关闭工具或更换模型",
            provider="ollama",
        )
    if status_code >= 500:
        raise LLMError("本地模型服务暂时不可用，请稍后再试", provider="ollama", retryable=True)
    raise LLMProtocolError(
        "本地模型不存在或 Ollama 未启动，请检查模型名称与服务地址",
        provider="ollama",
    )


def _tool_calls(raw: object) -> list[ToolCall]:
    if not isinstance(raw, list):
        return []
    calls: list[ToolCall] = []
    for index, item in enumerate(raw):
        if not isinstance(item, dict):
            continue
        function = item.get("function") or item
        if not isinstance(function, dict):
            continue
        name = function.get("name")
        if not isinstance(name, str) or not name:
            raise LLMProtocolError("本地模型返回的工具调用无法识别", provider="ollama")
        args = _arguments(function.get("arguments"))
        call_id = item.get("id")
        calls.append(
            ToolCall(
                name=name,
                args=args,
                call_id=call_id if isinstance(call_id, str) and call_id else f"call_{index}",
            )
        )
    return calls


def _arguments(raw: object) -> dict[str, Any]:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            raise LLMProtocolError("模型返回的工具参数无法解析", provider="ollama") from None
        if not isinstance(parsed, dict):
            raise LLMProtocolError("模型返回的工具参数无法解析", provider="ollama")
        return parsed
    raise LLMProtocolError("模型返回的工具参数无法解析", provider="ollama")


def _as_int(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    return int(value)
