"""OpenAI 兼容的 chat/completions 流式调用。"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import httpx

from waimaoban.errors import LLMError
from waimaoban.llm.base import (
    LLMAuthError,
    LLMMessage,
    LLMProtocolError,
    LLMProvider,
    LLMRateLimitError,
    StreamEvent,
    ToolCall,
    ToolSpec,
    Usage,
)

logger = logging.getLogger("waimaoban.llm")

# 连接 5 秒；读 180 秒（流式按相邻 chunk 间隔计，需容忍本地大模型冷启动加载）。
_TIMEOUT = httpx.Timeout(180.0, connect=5.0)


class OpenAICompatibleProvider(LLMProvider):
    provider_name = "openai_compatible"

    def __init__(
        self,
        *,
        api_key: str,
        base_url: str,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key = api_key
        self._base_url = base_url.rstrip("/")
        self._client = client

    async def stream(
        self,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec],
        model: str,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        if not self._api_key:
            raise LLMAuthError(
                "模型 API 密钥无效，请在设置→模型中检查",
                provider=self.provider_name,
            )
        client = self._client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=_TIMEOUT)
        pending: dict[int, dict[str, str]] = {}
        usage = Usage()
        try:
            async with client.stream(
                "POST",
                f"{self._base_url}/chat/completions",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json=_payload(messages, tools, model, max_tokens),
            ) as response:
                if response.status_code != 200:
                    await response.aread()
                    _raise_status(response.status_code, self.provider_name)
                async for line in response.aiter_lines():
                    payload = _sse_payload(line, self.provider_name)
                    if payload is None:
                        continue
                    if isinstance(payload, _Done):
                        break
                    for event in _events_from_chunk(payload, pending):
                        yield event
                    parsed = _usage_from_chunk(payload)
                    if parsed is not None:
                        usage = parsed
            tool_calls = _finish_tool_calls(pending, self.provider_name)
            if tool_calls:
                yield StreamEvent.with_tool_calls(tool_calls)
            yield StreamEvent.done(usage)
        except httpx.HTTPError:
            logger.warning("连接模型服务失败：openai_compatible")
            raise LLMError(
                "无法连接模型服务，请检查地址是否可用",
                provider=self.provider_name,
                retryable=True,
            ) from None
        finally:
            if owns_client:
                await client.aclose()

    async def embed(self, texts: Sequence[str], model: str) -> list[list[float]]:
        if not self._api_key:
            raise LLMAuthError(
                "模型 API 密钥无效，请在设置→模型中检查",
                provider=self.provider_name,
            )
        client = self._client
        owns_client = client is None
        if client is None:
            client = httpx.AsyncClient(timeout=_TIMEOUT)
        try:
            response = await client.post(
                f"{self._base_url}/embeddings",
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
                json={"model": model, "input": list(texts)},
            )
            if response.status_code != 200:
                _raise_status(response.status_code, self.provider_name)
            payload = response.json()
        except httpx.HTTPError:
            logger.warning("连接向量服务失败：openai_compatible")
            raise LLMError(
                "无法连接模型服务，请检查地址是否可用",
                provider=self.provider_name,
                retryable=True,
            ) from None
        finally:
            if owns_client:
                await client.aclose()
        return _embeddings(payload, len(texts), self.provider_name)


class _Done:
    pass


_DONE = _Done()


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
        "stream_options": {"include_usage": True},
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
        body["max_tokens"] = max_tokens
    return body


def _wire_message(item: LLMMessage) -> dict[str, Any]:
    body: dict[str, Any] = {"role": item.role, "content": item.content}
    if item.role == "tool" and item.tool_call_id:
        body["tool_call_id"] = item.tool_call_id
    if item.role == "tool" and item.name:
        body["name"] = item.name
    if item.tool_calls:
        body["tool_calls"] = [
            {
                "id": call.call_id,
                "type": "function",
                "function": {
                    "name": call.name,
                    "arguments": json.dumps(call.args, ensure_ascii=False),
                },
            }
            for call in item.tool_calls
        ]
    return body


def _raise_status(status_code: int, provider: str) -> None:
    logger.warning("模型服务返回错误状态：%s %s", provider, status_code)
    if status_code in {401, 403}:
        raise LLMAuthError("模型 API 密钥无效，请在设置→模型中检查", provider=provider)
    if status_code == 429:
        raise LLMRateLimitError("模型服务繁忙，请稍后再试", provider=provider)
    if status_code >= 500:
        raise LLMError("模型服务暂时不可用，请稍后再试", provider=provider, retryable=True)
    raise LLMProtocolError("模型服务返回了无法识别的响应", provider=provider)


def _sse_payload(line: str, provider: str) -> dict[str, Any] | _Done | None:
    text = line.strip()
    if not text or text.startswith(":"):
        return None
    if not text.startswith("data:"):
        return None
    data = text[5:].strip()
    if data == "[DONE]":
        return _DONE
    try:
        payload = json.loads(data)
    except json.JSONDecodeError:
        raise LLMProtocolError("模型服务返回了无法识别的响应", provider=provider) from None
    if not isinstance(payload, dict):
        raise LLMProtocolError("模型服务返回了无法识别的响应", provider=provider)
    return payload


def _embeddings(payload: object, expected: int, provider: str) -> list[list[float]]:
    if not isinstance(payload, dict):
        raise LLMProtocolError("模型服务返回了无法识别的响应", provider=provider)
    data = payload.get("data")
    if not isinstance(data, list):
        raise LLMProtocolError("向量化结果无法解析", provider=provider)
    ordered: list[list[float] | None] = [None] * expected
    for item in data:
        if not isinstance(item, dict):
            raise LLMProtocolError("向量化结果无法解析", provider=provider)
        index = item.get("index", 0)
        embedding = item.get("embedding")
        if isinstance(index, bool) or not isinstance(index, int):
            raise LLMProtocolError("向量化结果无法解析", provider=provider)
        if index < 0 or index >= expected or not isinstance(embedding, list):
            raise LLMProtocolError("向量化结果无法解析", provider=provider)
        ordered[index] = [float(value) for value in embedding]
    if any(item is None for item in ordered):
        raise LLMProtocolError("向量化结果不完整", provider=provider)
    return [item for item in ordered if item is not None]


def _events_from_chunk(
    payload: dict[str, Any],
    pending: dict[int, dict[str, str]],
) -> list[StreamEvent]:
    events: list[StreamEvent] = []
    choices = payload.get("choices") or []
    if not choices or not isinstance(choices, list):
        return events
    choice = choices[0]
    if not isinstance(choice, dict):
        return events
    delta = choice.get("delta") or {}
    if not isinstance(delta, dict):
        return events
    content = delta.get("content")
    if isinstance(content, str) and content:
        events.append(StreamEvent.token(content))
    raw_calls = delta.get("tool_calls") or []
    if isinstance(raw_calls, list):
        for item in raw_calls:
            if isinstance(item, dict):
                _merge_tool_delta(pending, item)
    return events


def _merge_tool_delta(pending: dict[int, dict[str, str]], item: dict[str, Any]) -> None:
    index = int(item.get("index", 0))
    slot = pending.setdefault(index, {"id": "", "name": "", "arguments": ""})
    call_id = item.get("id")
    if isinstance(call_id, str) and call_id:
        slot["id"] = call_id
    function = item.get("function") or {}
    if not isinstance(function, dict):
        return
    name = function.get("name")
    if isinstance(name, str) and name:
        slot["name"] = name
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        slot["arguments"] += arguments


def _usage_from_chunk(payload: dict[str, Any]) -> Usage | None:
    raw = payload.get("usage")
    if not isinstance(raw, dict):
        return None
    return Usage(
        input_tokens=_as_int(raw.get("prompt_tokens")),
        output_tokens=_as_int(raw.get("completion_tokens")),
    )


def _finish_tool_calls(
    pending: dict[int, dict[str, str]],
    provider: str,
) -> list[ToolCall]:
    calls: list[ToolCall] = []
    for index in sorted(pending):
        slot = pending[index]
        raw_args = slot["arguments"].strip()
        if not raw_args:
            args: dict[str, Any] = {}
        else:
            try:
                parsed = json.loads(raw_args)
            except json.JSONDecodeError:
                raise LLMProtocolError("模型返回的工具参数无法解析", provider=provider) from None
            if not isinstance(parsed, dict):
                raise LLMProtocolError("模型返回的工具参数无法解析", provider=provider)
            args = parsed
        calls.append(
            ToolCall(
                name=slot["name"],
                args=args,
                call_id=slot["id"] or f"call_{index}",
            )
        )
    return calls


def _as_int(value: object) -> int:
    if isinstance(value, bool) or value is None:
        return 0
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return 0
