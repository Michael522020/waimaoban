"""用官方 MCP SDK 连接 stdio 与 Streamable HTTP，并把工具结果收成文本。"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from contextlib import AsyncExitStack
from dataclasses import dataclass
from typing import Any, Protocol

import httpx2
from mcp import Client
from mcp.client.stdio import StdioServerParameters
from mcp.client.streamable_http import streamable_http_client

from waimaoban.db.mcp import McpServerRecord

_MAX_PAGES = 20
_DELAYS = (1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 60.0)
_MAX_FAILS = 10


@dataclass(frozen=True)
class DiscoveredTool:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class McpToolView:
    name: str
    description: str
    parameters: dict[str, Any]
    dangerous: bool
    server_id: str
    remote_name: str


class McpLink(Protocol):
    async def list_tools(self) -> list[DiscoveredTool]: ...

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str: ...

    async def aclose(self) -> None: ...


@dataclass
class _Job:
    kind: str
    future: asyncio.Future[Any]
    name: str = ""
    arguments: dict[str, Any] | None = None


class SdkLink:
    """把 MCP 会话固定在一条任务上，避免跨任务关闭连接。"""

    def __init__(self) -> None:
        self._target: str | StdioServerParameters | _BearerHttp | None = None
        self._inbox: asyncio.Queue[_Job] = asyncio.Queue()
        self._worker: asyncio.Task[None] | None = None

    async def open(self, record: McpServerRecord, credential: str) -> None:
        if record.transport == "http":
            self._target = _BearerHttp(record.url, credential) if credential else record.url
        else:
            env = {"WAIMAOBAN_MCP_CREDENTIAL": credential} if credential else None
            self._target = StdioServerParameters(
                command=record.command,
                args=list(record.args),
                env=env,
            )
        started: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._worker = asyncio.create_task(self._serve(started), name="mcp-session")
        try:
            await started
        except asyncio.CancelledError:
            await self.aclose()
            if started.done() and not started.cancelled():
                started.exception()
            raise

    async def list_tools(self) -> list[DiscoveredTool]:
        found = await self._submit("list")
        if not isinstance(found, list):
            raise ConnectionError("MCP 工具清单无效")
        tools: list[DiscoveredTool] = []
        for item in found:
            if not isinstance(item, DiscoveredTool):
                raise ConnectionError("MCP 工具清单无效")
            tools.append(item)
        return tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        result = await self._submit("call", name, arguments)
        return render_tool_result(result)

    async def aclose(self) -> None:
        worker = self._worker
        if worker is None or worker.done():
            return
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        await self._inbox.put(_Job("close", future))
        await asyncio.wait({future, worker}, return_when=asyncio.FIRST_COMPLETED)
        if not future.done():
            return
        await worker

    async def _submit(
        self,
        kind: str,
        name: str = "",
        arguments: dict[str, Any] | None = None,
    ) -> Any:
        worker = self._worker
        if worker is None or worker.done():
            raise ConnectionError("MCP 会话已关闭")
        future: asyncio.Future[Any] = asyncio.get_running_loop().create_future()
        await self._inbox.put(_Job(kind, future, name, arguments))
        return await future

    async def _serve(self, started: asyncio.Future[None]) -> None:
        target = self._target
        if target is None:
            started.set_exception(ConnectionError("MCP 会话尚未配置"))
            return
        client = Client(target, read_timeout_seconds=30)
        try:
            await client.__aenter__()
        except Exception as exc:
            if not started.done():
                started.set_exception(exc)
            return
        try:
            if not started.done():
                started.set_result(None)
            while True:
                job = await self._inbox.get()
                if job.kind == "close":
                    _resolve(job, None)
                    return
                try:
                    if job.kind == "list":
                        value: Any = await _collect_tools(client)
                    else:
                        value = await client.call_tool(
                            job.name,
                            job.arguments or {},
                            read_timeout_seconds=30,
                        )
                    _resolve(job, value)
                except Exception as exc:
                    _reject(job, exc)
        finally:
            await client.__aexit__(None, None, None)


def _resolve(job: _Job, value: Any) -> None:
    if not job.future.done():
        job.future.set_result(value)


def _reject(job: _Job, exc: Exception) -> None:
    if not job.future.done():
        job.future.set_exception(exc)


async def _collect_tools(client: Client) -> list[DiscoveredTool]:
    found: list[DiscoveredTool] = []
    cursor: str | None = None
    for _ in range(_MAX_PAGES):
        page = await client.list_tools(cursor=cursor)
        for tool in page.tools:
            schema = tool.input_schema if isinstance(tool.input_schema, dict) else {}
            if schema.get("type") != "object":
                schema = {"type": "object", "properties": schema.get("properties", {})}
            found.append(
                DiscoveredTool(
                    name=tool.name,
                    description=(tool.description or tool.name).strip() or tool.name,
                    parameters=schema,
                )
            )
        cursor = page.next_cursor
        if not cursor:
            break
    return found


class _BearerHttp:
    """给 Streamable HTTP 带上凭证。凭证只进请求头。"""

    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token
        self._stack = AsyncExitStack()

    async def __aenter__(self) -> Any:
        http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {self._token}"})
        await self._stack.enter_async_context(http)
        return await self._stack.enter_async_context(
            streamable_http_client(self._url, http_client=http)
        )

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        await self._stack.aclose()


def public_tool_name(server_id: str, tool_name: str) -> str:
    prefix = "mcp_" + server_id.replace("-", "")[:8]
    safe = "".join(char if char.isalnum() or char in "_-" else "_" for char in tool_name)
    safe = safe.strip("_") or "tool"
    return f"{prefix}_{safe}"[:64]


def retry_delay(fail_count: int, delays: Sequence[float] = _DELAYS) -> float | None:
    """失败次数达到上限后不再重试。次数从 1 开始。"""
    if fail_count >= _MAX_FAILS or not delays:
        return None
    index = min(fail_count - 1, len(delays) - 1)
    return float(delays[index])


def render_tool_result(result: object) -> str:
    failed = bool(getattr(result, "is_error", False))
    text = _text_blocks(result)
    if failed:
        return text or "MCP 工具执行失败"
    if text:
        return text
    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return json.dumps(structured, ensure_ascii=False)
    return "MCP 工具没有返回内容"


def _text_blocks(result: object) -> str:
    content = getattr(result, "content", None)
    if not isinstance(content, list):
        return ""
    parts: list[str] = []
    for block in content:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text.strip():
            parts.append(text.strip())
    return "\n".join(parts)
