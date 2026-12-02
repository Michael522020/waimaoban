"""按模型表把调用分发到具体提供方，并回写 token 用量。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence

from waimaoban.config import Settings, read_secret
from waimaoban.db import Database, ModelRecord, add_model_usage, get_model, insert_audit
from waimaoban.errors import ConfigError
from waimaoban.llm.base import (
    LLMMessage,
    LLMProtocolError,
    LLMProvider,
    LLMResponse,
    StreamEvent,
    ToolCall,
    ToolSpec,
    Usage,
)
from waimaoban.llm.providers import OllamaProvider, OpenAICompatibleProvider
from waimaoban.llm.vectors import fit_vector

logger = logging.getLogger("waimaoban.llm")

_OLLAMA_DEFAULT = "http://127.0.0.1:11434"


class LLMRunner:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._database = database
        self._settings = settings
        self._overrides: dict[str, LLMProvider] = {}
        self._redactor: (
            Callable[[list[LLMMessage]], Awaitable[tuple[list[LLMMessage], int]]] | None
        ) = None

    def use_provider(self, name: str, provider: LLMProvider) -> None:
        """测试注入。正式调用仍按模型表里的 provider 字段选择。"""
        self._overrides[name] = provider

    def set_redactor(
        self,
        redactor: Callable[[list[LLMMessage]], Awaitable[tuple[list[LLMMessage], int]]],
    ) -> None:
        """由装配层注入。云端调用前脱敏，本模块不依赖工具层。"""
        self._redactor = redactor

    async def stream(
        self,
        model_id: str,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec] | None = None,
        *,
        max_tokens: int | None = None,
    ) -> AsyncIterator[StreamEvent]:
        record = await self._require(model_id)
        outbound = await self._outbound(record, list(messages))
        provider, owns = await self._resolve(record)
        usage = Usage()
        try:
            async for event in provider.stream(
                outbound,
                tools or [],
                record.model_name,
                max_tokens=max_tokens,
            ):
                if event.kind == "done" and event.usage is not None:
                    usage = event.usage
                yield event
        finally:
            if owns:
                await provider.aclose()
            await add_model_usage(
                self._database,
                model_id,
                usage.input_tokens,
                usage.output_tokens,
            )

    async def call(
        self,
        model_id: str,
        messages: Sequence[LLMMessage],
        tools: Sequence[ToolSpec] | None = None,
        *,
        max_tokens: int | None = None,
    ) -> LLMResponse:
        texts: list[str] = []
        tool_calls: list[ToolCall] = []
        usage = Usage()
        async for event in self.stream(model_id, messages, tools, max_tokens=max_tokens):
            if event.kind == "token":
                texts.append(event.text)
            elif event.kind == "tool_calls":
                tool_calls.extend(event.tool_calls)
            elif event.kind == "done" and event.usage is not None:
                usage = event.usage
        return LLMResponse(text="".join(texts), tool_calls=tool_calls, usage=usage)

    async def embed(
        self,
        model_id: str,
        texts: Sequence[str],
        *,
        dim: int | None = None,
    ) -> list[list[float]]:
        """云端 embedding 优先，模型表里的 Ollama 记录走本地向量接口。"""
        if not texts:
            return []
        record = await self._require(model_id)
        safe_texts = list(texts)
        if self._settings.redact_pii and record.provider != "ollama" and self._redactor is not None:
            wrapped = [LLMMessage(role="user", content=item) for item in texts]
            cleaned, count = await self._redactor(wrapped)
            await self._audit_redaction(count)
            safe_texts = [item.content for item in cleaned]
        provider, owns = await self._resolve(record)
        try:
            raw = await provider.embed(safe_texts, record.model_name)
        finally:
            if owns:
                await provider.aclose()
        if len(raw) != len(safe_texts):
            raise LLMProtocolError("向量化结果不完整", provider=record.provider)
        fitted: list[list[float]] = []
        target = dim if dim is not None and dim > 0 else None
        try:
            for item in raw:
                vector = fit_vector(item, target)
                if target is None:
                    target = len(vector)
                fitted.append(vector)
        except ValueError as exc:
            raise LLMProtocolError("向量化结果无效", provider=record.provider) from exc
        return fitted

    async def test_model(self, model_id: str) -> dict[str, object]:
        """发一条最多 1 token 的探测。"""
        response = await self.call(
            model_id,
            [LLMMessage(role="user", content="请只回复一个字：好")],
            [],
            max_tokens=1,
        )
        return {
            "ok": True,
            "model_id": model_id,
            "text": response.text,
            "usage": {
                "input_tokens": response.usage.input_tokens,
                "output_tokens": response.usage.output_tokens,
            },
        }

    async def _require(self, model_id: str) -> ModelRecord:
        async with self._database.acquire() as connection:
            record = await get_model(connection, model_id)
        if record is None:
            raise ConfigError("模型不存在")
        return record

    async def _resolve(self, record: ModelRecord) -> tuple[LLMProvider, bool]:
        override = self._overrides.get(record.provider)
        if override is not None:
            return override, False
        api_key = ""
        if record.api_key_ref:
            api_key = await asyncio.to_thread(read_secret, self._settings, record.api_key_ref)
        if record.provider == "openai_compatible":
            logger.info("使用 OpenAI 兼容模型：%s", record.id)
            return OpenAICompatibleProvider(api_key=api_key, base_url=record.base_url), True
        if record.provider == "ollama":
            logger.info("使用本地 Ollama 模型：%s", record.id)
            return OllamaProvider(base_url=record.base_url or _OLLAMA_DEFAULT), True
        raise LLMProtocolError("不支持的模型提供方", provider=record.provider)

    async def _outbound(self, record: ModelRecord, messages: list[LLMMessage]) -> list[LLMMessage]:
        if not self._settings.redact_pii or record.provider == "ollama" or self._redactor is None:
            return messages
        cleaned, count = await self._redactor(messages)
        await self._audit_redaction(count)
        return cleaned

    async def _audit_redaction(self, count: int) -> None:
        if count <= 0:
            return
        async with self._database.acquire() as connection:
            await insert_audit(
                connection,
                user_id=None,
                tool="pii.redact",
                args={"count": count},
                result=f"已脱敏 {count} 处",
            )
