"""工具分发。危险工具先审批，超时或未决一律拒绝且不执行。"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from waimaoban.db import (
    ApprovalRecord,
    Database,
    get_approval,
    insert_approval,
    insert_audit,
    list_pending_approvals,
    set_approval_status,
)
from waimaoban.errors import (
    ApprovalTimeoutError,
    AuthError,
    ConfigError,
    ToolDeniedError,
    error_to_message,
)
from waimaoban.llm import ToolCall, ToolSpec
from waimaoban.mcp import McpService, McpToolView
from waimaoban.tools.guard import ToolGuard
from waimaoban.tools.registry import RegisteredTool, ToolContext, ToolRegistry

logger = logging.getLogger("waimaoban.tools")

_APPROVAL_TTL = timedelta(minutes=5)


@dataclass
class PendingApproval:
    approval_id: str
    tool: RegisteredTool
    call: ToolCall
    future: asyncio.Future[str]


@dataclass
class ToolStep:
    text: str
    pending: PendingApproval | None = None

    def approval_event(self) -> dict[str, Any] | None:
        if self.pending is None:
            return None
        return {
            "approval_id": self.pending.approval_id,
            "tool": self.pending.call.name,
            "args": self.pending.call.args,
        }


class ToolBus:
    def __init__(
        self,
        registry: ToolRegistry,
        database: Database,
        guard: ToolGuard,
        mcp: McpService | None = None,
        *,
        timeout_seconds: float = 300,
    ) -> None:
        self._registry = registry
        self._database = database
        self._guard = guard
        self._mcp = mcp
        self.timeout_seconds = timeout_seconds
        self._waiters: dict[str, asyncio.Future[str]] = {}
        self._lock = asyncio.Lock()

    def specs_for(self, expert_id: str, owner_id: str | None) -> list[ToolSpec]:
        specs = self._registry.specs_for(expert_id, owner_id)
        if self._mcp is None:
            return specs
        names = {item.name for item in specs}
        extra = [
            ToolSpec(name=view.name, description=view.description, parameters=view.parameters)
            for view in self._mcp.tools_for(expert_id)
            if view.name not in names
        ]
        return [*specs, *extra]

    async def expire_open(self) -> None:
        """启动时把仍挂起的审批一律拒绝，避免重启后补批准放行。"""
        async with self._database.acquire() as connection:
            records = await list_pending_approvals(connection, None)
        for record in records:
            await self._settle(record.id, "denied", "服务重启，审批已拒绝")

    async def begin(self, context: ToolContext, call: ToolCall) -> ToolStep:
        tool = self._registry.resolve(call.name, context.expert_id, context.owner_id)
        if tool is None and self._mcp is not None:
            view = self._mcp.find(call.name, context.expert_id)
            if view is not None:
                tool = _mcp_tool(view, self._mcp)
        if tool is None:
            message = "工具不存在或当前专家不可用"
            await self._audit(context, call.name, call.args, message)
            return ToolStep(text=message)
        if tool.category == "shell":
            denied = self._guard_command(call.args)
            if denied is not None:
                await self._audit(context, tool.spec.name, call.args, denied)
                return ToolStep(text=denied)
        if not tool.dangerous:
            text = await self._run(context, tool, call.args)
            return ToolStep(text=text)
        approval_id = str(uuid.uuid4())
        now = datetime.now(UTC)
        record = ApprovalRecord(
            id=approval_id,
            tool_call_id=call.call_id,
            status="pending",
            expires_at=(now + _APPROVAL_TTL).isoformat(),
            created_at=now.isoformat(),
            user_id=context.user_id,
            expert_id=context.expert_id,
            tool=tool.spec.name,
            args=call.args,
        )
        async with self._database.acquire() as connection:
            await insert_approval(connection, record)
        future: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._waiters[approval_id] = future
        return ToolStep(
            text="",
            pending=PendingApproval(
                approval_id=approval_id,
                tool=tool,
                call=call,
                future=future,
            ),
        )

    async def complete(
        self,
        context: ToolContext,
        pending: PendingApproval,
        stop: asyncio.Event,
    ) -> str:
        decision = await self._wait_decision(pending.future, stop)
        self._waiters.pop(pending.approval_id, None)
        if decision == "approved":
            record = await self._load(pending.approval_id)
            if record is None or record.status != "approved" or _expired(record.expires_at):
                await self._settle(pending.approval_id, "denied", "审批超时，已拒绝执行")
                return "审批超时，已拒绝执行"
            return await self._run(context, pending.tool, pending.call.args)
        if decision == "timeout":
            await self._settle(pending.approval_id, "denied", "审批超时，已拒绝执行")
            return "审批超时，已拒绝执行"
        if decision == "stopped":
            await self._settle(pending.approval_id, "denied", "已停止生成，未执行该工具")
            return "已停止生成，未执行该工具"
        return "已拒绝执行该工具"

    async def decide(self, approval_id: str, user_id: str, *, approved: bool) -> str:
        record = await self._load(approval_id)
        if record is None or record.user_id != user_id:
            raise AuthError("审批不存在", status_code=404)
        if record.status != "pending":
            raise ConfigError("该审批已处理")
        if _expired(record.expires_at):
            await self._settle(approval_id, "denied", "审批超时，已拒绝执行")
            raise ApprovalTimeoutError("审批超时，已拒绝执行")
        status = "approved" if approved else "denied"
        reason = "已批准" if approved else "已拒绝执行该工具"
        final = await self._settle(approval_id, status, reason)
        if final != status:
            raise ConfigError("该审批已处理")
        return reason

    async def pending_for(self, user_id: str) -> list[ApprovalRecord]:
        async with self._database.acquire() as connection:
            records = await list_pending_approvals(connection, user_id)
        visible: list[ApprovalRecord] = []
        for record in records:
            if _expired(record.expires_at):
                await self._settle(record.id, "denied", "审批超时，已拒绝执行")
            else:
                visible.append(record)
        return visible

    async def _wait_decision(self, future: asyncio.Future[str], stop: asyncio.Event) -> str:
        async def from_future() -> str:
            return await future

        async def from_stop() -> str:
            await stop.wait()
            return "stopped"

        async def from_timeout() -> str:
            await asyncio.sleep(self.timeout_seconds)
            return "timeout"

        tasks = (
            asyncio.create_task(from_future()),
            asyncio.create_task(from_stop()),
            asyncio.create_task(from_timeout()),
        )
        try:
            done, _pending = await asyncio.wait(set(tasks), return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if tasks[0] in done and not tasks[0].cancelled():
            result = tasks[0].result()
            if isinstance(result, str) and result:
                return result
        if stop.is_set():
            return "stopped"
        return "timeout"

    async def _settle(self, approval_id: str, status: str, reason: str) -> str:
        async with self._lock:
            record = await self._load(approval_id)
            if record is None:
                return "denied"
            if record.status != "pending":
                return record.status
            if status == "approved" and _expired(record.expires_at):
                status = "denied"
                reason = "审批超时，已拒绝执行"
            async with self._database.acquire() as connection:
                await set_approval_status(connection, approval_id, status)
            if status != "approved":
                await self._audit_record(record, reason)
            future = self._waiters.get(approval_id)
            if future is not None and not future.done():
                future.set_result(status)
            return status

    async def _run(self, context: ToolContext, tool: RegisteredTool, args: dict[str, Any]) -> str:
        if tool.category == "shell":
            denied = self._guard_command(args)
            if denied is not None:
                await self._audit(context, tool.spec.name, args, denied)
                return denied
        try:
            text = await tool.handler(context, args)
        except ToolDeniedError as exc:
            await self._audit(context, tool.spec.name, args, exc.message)
            return exc.message
        except Exception as exc:
            logger.warning("工具执行失败：%s", tool.spec.name)
            message = error_to_message(exc)
            await self._audit(context, tool.spec.name, args, message)
            return message
        await self._audit(context, tool.spec.name, args, text)
        return text

    def _guard_command(self, args: dict[str, Any]) -> str | None:
        command = args.get("command")
        if not isinstance(command, str):
            command = ""
        try:
            self._guard.check(command)
        except ToolDeniedError as exc:
            return exc.message
        return None

    async def _load(self, approval_id: str) -> ApprovalRecord | None:
        async with self._database.acquire() as connection:
            return await get_approval(connection, approval_id)

    async def _audit(
        self,
        context: ToolContext,
        tool: str,
        args: dict[str, Any],
        result: str,
    ) -> None:
        async with self._database.acquire() as connection:
            await insert_audit(
                connection,
                user_id=context.user_id,
                tool=tool,
                args=args,
                result=result,
            )

    async def _audit_record(self, record: ApprovalRecord, result: str) -> None:
        await self._audit(
            ToolContext(
                expert_id=record.expert_id,
                user_id=record.user_id,
                owner_id=None,
                workspace=Path("."),
            ),
            record.tool or "tool",
            record.args,
            result,
        )


def _mcp_tool(view: McpToolView, service: McpService) -> RegisteredTool:
    async def handler(context: ToolContext, args: dict[str, Any]) -> str:
        _ = context
        return await service.call(view, args)

    return RegisteredTool(
        spec=ToolSpec(name=view.name, description=view.description, parameters=view.parameters),
        handler=handler,
        dangerous=view.dangerous,
        category="mcp",
    )


def _expired(expires_at: str) -> bool:
    try:
        moment = datetime.fromisoformat(expires_at)
    except ValueError:
        return True
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return datetime.now(UTC) >= moment
