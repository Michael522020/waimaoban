"""MCP 服务登记、连接和专家绑定。连不上的服务不进入工具清单。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from waimaoban.config import Settings, delete_secret, read_secret, write_secret
from waimaoban.db import Database, get_expert
from waimaoban.db.mcp import (
    McpServerRecord,
    delete_mcp_server,
    insert_mcp_server,
    list_mcp_bindings,
    list_mcp_servers,
    replace_mcp_bindings,
    update_mcp_server,
)
from waimaoban.errors import ConfigError
from waimaoban.mcp.client import (
    DiscoveredTool,
    McpLink,
    McpToolView,
    SdkLink,
    public_tool_name,
    retry_delay,
)

logger = logging.getLogger("waimaoban.mcp")

_MAX_NAME = 40
CALL_TIMEOUT_SECONDS = 30
OpenLink = Callable[[McpServerRecord, str], Awaitable[McpLink]]


@dataclass(frozen=True)
class McpDraft:
    name: str
    transport: str
    command: str
    args: tuple[str, ...]
    url: str
    credential: str
    require_approval: bool
    expert_ids: tuple[str, ...]


class McpService:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        opener: OpenLink | None = None,
    ) -> None:
        self._database = database
        self._settings = settings
        self._opener = opener or _open_sdk
        self._links: dict[str, McpLink] = {}
        self._tools: dict[str, tuple[DiscoveredTool, ...]] = {}
        self._bound: dict[str, frozenset[str]] = {}
        self._meta: dict[str, McpServerRecord] = {}
        self._retries: dict[str, asyncio.Task[None]] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._lock = asyncio.Lock()
        self._connect_lock = asyncio.Lock()
        self._closed = False

    async def startup(self) -> None:
        async with self._database.acquire() as connection:
            records = await list_mcp_servers(connection, None)
            bindings = await list_mcp_bindings(connection)
        async with self._lock:
            self._meta = {item.id: item for item in records}
            self._bound = {key: frozenset(value) for key, value in bindings.items()}
        for record in records:
            if record.enabled and record.status != "disabled":
                self._spawn(self._connect_guarded(record.id))

    async def shutdown(self) -> None:
        self._closed = True
        tasks = list(self._tasks) + list(self._retries.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        links = list(self._links.values())
        self._links.clear()
        for link in links:
            await link.aclose()

    async def create(self, owner_id: str, draft: McpDraft) -> McpServerRecord:
        checked = _validate(draft)
        expert_ids = await self._owned_experts(owner_id, checked.expert_ids)
        record = McpServerRecord(
            id=str(uuid.uuid4()),
            name=checked.name,
            transport=checked.transport,
            command=checked.command,
            args=checked.args,
            url=checked.url,
            credential_ref="",
            enabled=True,
            require_approval=checked.require_approval,
            owner_id=owner_id,
            status="configuring",
            last_error="",
            fail_count=0,
            created_at=datetime.now(UTC).isoformat(),
        )
        if checked.credential:
            secret_ref = await self._store_secret(record.id, checked.credential)
            record = _replace(record, credential_ref=secret_ref)
        async with self._database.acquire() as connection:
            await insert_mcp_server(connection, record)
            await replace_mcp_bindings(connection, record.id, expert_ids)
        async with self._lock:
            self._meta[record.id] = record
            self._bound[record.id] = frozenset(expert_ids)
        self._spawn(self._connect_guarded(record.id))
        return record

    async def list_servers(self, viewer_id: str | None) -> list[McpServerRecord]:
        async with self._lock:
            records = list(self._meta.values())
        if viewer_id is not None:
            records = [item for item in records if item.owner_id == viewer_id]
        return sorted(records, key=lambda item: (item.created_at, item.id))

    async def get_server(self, server_id: str, viewer_id: str | None) -> McpServerRecord | None:
        async with self._lock:
            record = self._meta.get(server_id)
        if record is None or (viewer_id is not None and record.owner_id != viewer_id):
            return None
        return record

    def expert_ids(self, server_id: str) -> tuple[str, ...]:
        return tuple(sorted(self._bound.get(server_id, ())))

    def tool_views(self, server_id: str) -> tuple[McpToolView, ...]:
        record = self._meta.get(server_id)
        tools = self._tools.get(server_id, ())
        if record is None:
            return ()
        return tuple(_view(record, tool) for tool in tools)

    def tools_for(self, expert_id: str) -> list[McpToolView]:
        views: list[McpToolView] = []
        for server_id, experts in self._bound.items():
            if expert_id not in experts:
                continue
            views.extend(self.tool_views(server_id))
        return views

    def find(self, name: str, expert_id: str) -> McpToolView | None:
        for view in self.tools_for(expert_id):
            if view.name == name:
                return view
        return None

    async def call(self, view: McpToolView, arguments: dict[str, object]) -> str:
        payload = {str(key): value for key, value in arguments.items()}
        link = self._links.get(view.server_id)
        if link is None:
            await self._connect_guarded(view.server_id)
            link = self._links.get(view.server_id)
            if link is None:
                return "MCP 服务暂时不可用，请稍后重试"
        try:
            return await asyncio.wait_for(
                link.call_tool(view.remote_name, payload),
                CALL_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            return "MCP 工具调用超时，请稍后重试"
        except Exception as exc:
            logger.warning("MCP 调用失败：%s %s", view.server_id, type(exc).__name__)
            await self._drop_link(view.server_id)
            await self._connect_guarded(view.server_id)
            retry = self._links.get(view.server_id)
            if retry is None:
                return "MCP 服务暂时不可用，请稍后重试"
            try:
                return await asyncio.wait_for(
                    retry.call_tool(view.remote_name, payload),
                    CALL_TIMEOUT_SECONDS,
                )
            except TimeoutError:
                return "MCP 工具调用超时，请稍后重试"
            except Exception as again:
                logger.warning("MCP 重连后仍失败：%s %s", view.server_id, type(again).__name__)
                await self._note_failure(view.server_id, "MCP 服务暂时不可用，请稍后重试")
                return "MCP 服务暂时不可用，请稍后重试"

    async def update(
        self,
        server_id: str,
        owner_id: str | None,
        draft: McpDraft,
    ) -> McpServerRecord:
        current = await self._require(server_id, owner_id)
        checked = _validate(draft)
        expert_ids = await self._owned_experts(current.owner_id or "", checked.expert_ids)
        credential_ref = current.credential_ref
        if checked.credential:
            credential_ref = await self._store_secret(server_id, checked.credential)
        updated = _replace(
            current,
            name=checked.name,
            transport=checked.transport,
            command=checked.command,
            args=checked.args,
            url=checked.url,
            credential_ref=credential_ref,
            require_approval=checked.require_approval,
            enabled=True,
            status="configuring",
            last_error="",
            fail_count=0,
        )
        await self._save(updated, expert_ids)
        await self._drop_link(server_id)
        self._tools.pop(server_id, None)
        self._spawn(self._connect_guarded(server_id))
        return updated

    async def set_enabled(
        self,
        server_id: str,
        owner_id: str | None,
        enabled: bool,
    ) -> McpServerRecord:
        current = await self._require(server_id, owner_id)
        if not enabled:
            updated = _replace(
                current,
                enabled=False,
                status="disabled",
                last_error="",
                fail_count=0,
            )
            await self._save(updated, None)
            await self._drop_link(server_id)
            self._tools.pop(server_id, None)
            self._cancel_retry(server_id)
            return updated
        updated = _replace(current, enabled=True, status="configuring", last_error="", fail_count=0)
        await self._save(updated, None)
        self._spawn(self._connect_guarded(server_id))
        return updated

    async def set_approval(
        self,
        server_id: str,
        owner_id: str | None,
        required: bool,
    ) -> McpServerRecord:
        current = await self._require(server_id, owner_id)
        updated = _replace(current, require_approval=required)
        await self._save(updated, None)
        return updated

    async def bind(self, server_id: str, owner_id: str | None, expert_ids: list[str]) -> None:
        current = await self._require(server_id, owner_id)
        chosen = await self._owned_experts(current.owner_id or "", tuple(expert_ids))
        async with self._database.acquire() as connection:
            await replace_mcp_bindings(connection, server_id, chosen)
        async with self._lock:
            self._bound[server_id] = frozenset(chosen)

    async def remove(self, server_id: str, owner_id: str | None) -> None:
        current = await self._require(server_id, owner_id)
        await self._drop_link(server_id)
        self._cancel_retry(server_id)
        async with self._lock:
            self._meta.pop(server_id, None)
            self._bound.pop(server_id, None)
            self._tools.pop(server_id, None)
        async with self._database.acquire() as connection:
            await delete_mcp_server(connection, server_id)
        if current.credential_ref:
            await asyncio.to_thread(delete_secret, self._settings, current.credential_ref)

    async def test(self, server_id: str, owner_id: str | None) -> list[McpToolView]:
        record = await self._require(server_id, owner_id)
        if not record.enabled:
            raise ConfigError("MCP 服务已停用")
        await self._connect_guarded(server_id)
        views = self.tool_views(server_id)
        if not views and server_id not in self._links:
            latest = self._meta.get(server_id)
            message = latest.last_error if latest and latest.last_error else "MCP 服务连不上"
            raise ConfigError(message)
        return list(views)

    async def drop(self, server_id: str) -> None:
        """测试用：关掉当前会话，下一次调用会重新连接。"""
        await self._drop_link(server_id)
        current = self._meta.get(server_id)
        if current is not None and current.enabled:
            await self._save(_replace(current, status="reconnecting"), None)

    async def _connect_guarded(self, server_id: str) -> None:
        if self._closed:
            return
        async with self._connect_lock:
            await self._connect_once(server_id)

    async def _connect_once(self, server_id: str) -> None:
        async with self._lock:
            record = self._meta.get(server_id)
        if record is None or not record.enabled:
            return
        await self._save(_replace(record, status="connecting"), None)
        credential = ""
        if record.credential_ref:
            try:
                credential = await asyncio.to_thread(
                    read_secret,
                    self._settings,
                    record.credential_ref,
                )
            except ConfigError:
                await self._note_failure(server_id, "MCP 凭证文件不存在，请重新填写")
                return
        link: McpLink | None = None
        try:
            link = await self._opener(record, credential)
            tools = await link.list_tools()
        except Exception as exc:
            logger.warning("MCP 连接失败：%s %s", server_id, type(exc).__name__)
            if link is not None:
                await link.aclose()
            await self._note_failure(server_id, "MCP 服务连不上，已安排重试")
            return
        except BaseException:
            if link is not None:
                await link.aclose()
            raise
        previous = self._links.get(server_id)
        self._links[server_id] = link
        self._tools[server_id] = tuple(tools)
        self._cancel_retry(server_id)
        latest = self._meta.get(server_id) or record
        await self._save(_replace(latest, status="connected", last_error="", fail_count=0), None)
        if previous is not None and previous is not link:
            await previous.aclose()

    async def _note_failure(self, server_id: str, message: str) -> None:
        current = self._meta.get(server_id)
        if current is None or not current.enabled:
            return
        count = current.fail_count + 1
        delay = retry_delay(count)
        if delay is None:
            updated = _replace(
                current,
                enabled=False,
                status="disabled",
                last_error="MCP 服务连续连接失败，已停用",
                fail_count=count,
            )
            await self._save(updated, None)
            self._tools.pop(server_id, None)
            return
        await self._save(
            _replace(current, status="reconnecting", last_error=message, fail_count=count),
            None,
        )
        self._schedule(server_id, delay)

    async def _save(self, record: McpServerRecord, expert_ids: list[str] | None) -> None:
        async with self._database.acquire() as connection:
            await update_mcp_server(connection, record)
            if expert_ids is not None:
                await replace_mcp_bindings(connection, record.id, expert_ids)
        async with self._lock:
            self._meta[record.id] = record
            if expert_ids is not None:
                self._bound[record.id] = frozenset(expert_ids)

    async def _require(self, server_id: str, owner_id: str | None) -> McpServerRecord:
        record = await self.get_server(server_id, owner_id)
        if record is None:
            raise ConfigError("MCP 服务不存在")
        return record

    async def _owned_experts(self, owner_id: str, expert_ids: tuple[str, ...]) -> list[str]:
        chosen: list[str] = []
        async with self._database.acquire() as connection:
            for expert_id in dict.fromkeys(expert_ids):
                expert = await get_expert(connection, expert_id)
                if expert is None or expert.status == "deleted":
                    raise ConfigError("专家不存在")
                if expert.owner_id != owner_id:
                    raise ConfigError("只能绑定自己的专家")
                chosen.append(expert_id)
        return chosen

    async def _store_secret(self, server_id: str, credential: str) -> str:
        return await asyncio.to_thread(
            write_secret,
            self._settings,
            f"mcp/{server_id}.credential",
            credential,
        )

    async def _drop_link(self, server_id: str) -> None:
        link = self._links.pop(server_id, None)
        if link is not None:
            await link.aclose()

    def _schedule(self, server_id: str, delay: float) -> None:
        self._cancel_retry(server_id)
        task = asyncio.create_task(self._retry_later(server_id, delay))
        self._retries[server_id] = task
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _retry_later(self, server_id: str, delay: float) -> None:
        current = asyncio.current_task()
        try:
            await asyncio.sleep(delay)
            if self._closed:
                return
            await self._connect_guarded(server_id)
        finally:
            if self._retries.get(server_id) is current:
                self._retries.pop(server_id, None)

    def _cancel_retry(self, server_id: str) -> None:
        task = self._retries.pop(server_id, None)
        if task is not None and task is not asyncio.current_task():
            task.cancel()

    def _spawn(self, coro: Coroutine[Any, Any, None]) -> None:
        task: asyncio.Task[None] = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


def _view(record: McpServerRecord, tool: DiscoveredTool) -> McpToolView:
    return McpToolView(
        name=public_tool_name(record.id, tool.name),
        description=f"{record.name}：{tool.description}",
        parameters=tool.parameters,
        dangerous=record.require_approval,
        server_id=record.id,
        remote_name=tool.name,
    )


def _validate(draft: McpDraft) -> McpDraft:
    name = draft.name.strip()
    if not name:
        raise ConfigError("请填写 MCP 服务名称")
    if len(name) > _MAX_NAME:
        raise ConfigError("MCP 服务名称不能超过 40 个字")
    transport = draft.transport.strip()
    if transport not in {"stdio", "http"}:
        raise ConfigError("传输方式只支持 stdio 或 http")
    command = draft.command.strip()
    url = draft.url.strip()
    if transport == "stdio" and not command:
        raise ConfigError("请填写启动命令")
    if transport == "http":
        if not url:
            raise ConfigError("请填写服务地址")
        if not url.startswith(("http://", "https://")):
            raise ConfigError("服务地址必须以 http:// 或 https:// 开头")
    args = tuple(item.strip() for item in draft.args if item.strip())
    if any("\x00" in item or len(item) > 300 for item in (command, url, *args)):
        raise ConfigError("启动参数无效")
    return McpDraft(
        name=name,
        transport=transport,
        command=command,
        args=args,
        url=url,
        credential=draft.credential,
        require_approval=draft.require_approval,
        expert_ids=draft.expert_ids,
    )


def _replace(record: McpServerRecord, **changes: object) -> McpServerRecord:
    return replace(record, **changes)  # type: ignore[arg-type]


async def _open_sdk(record: McpServerRecord, credential: str) -> McpLink:
    link = SdkLink()
    await link.open(record, credential)
    return link
