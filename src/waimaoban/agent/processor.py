"""统一消息管线：路由、停用拒绝、崩溃恢复、运行时重建。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

from waimaoban.agent.context import ContextAssembler
from waimaoban.agent.events import StreamEvent
from waimaoban.agent.expert import Expert
from waimaoban.agent.extract import extract_and_store
from waimaoban.agent.inbound import InboundMessage
from waimaoban.agent.runtime import AgentRuntime
from waimaoban.config import Settings
from waimaoban.db import Database, fail_interrupted, get_expert, get_session, list_runnable_experts
from waimaoban.errors import ConfigError
from waimaoban.llm import LLMRunner
from waimaoban.memory import MemoryService
from waimaoban.tools import ToolBus

logger = logging.getLogger("waimaoban.agent")

_RUNNABLE = frozenset({"created", "active"})


@dataclass
class _Run:
    stop: asyncio.Event
    runtime: AgentRuntime


class Processor:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        runner: LLMRunner,
        assembler: ContextAssembler,
        memory_for: Callable[[str], MemoryService],
        bus: ToolBus,
    ) -> None:
        self._database = database
        self._settings = settings
        self._runner = runner
        self._assembler = assembler
        self._memory_for = memory_for
        self._bus = bus
        self._experts: dict[str, Expert] = {}
        self._runtimes: dict[str, AgentRuntime] = {}
        self._running: dict[str, _Run] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    async def recover(self) -> int:
        async with self._database.acquire() as connection:
            count = await fail_interrupted(connection)
        if count:
            logger.info("已将 %s 条中断消息标记为失败", count)
        return count

    async def load_active(self) -> None:
        async with self._database.acquire() as connection:
            records = await list_runnable_experts(connection)
        self._experts.clear()
        self._runtimes.clear()
        for record in records:
            expert = Expert.from_record(record)
            await asyncio.to_thread(expert.ensure_workspace, self._settings.agents_dir)
            self._place(expert)
        logger.info("已装载 %s 个专家运行时", len(self._runtimes))

    def upsert(self, expert: Expert) -> None:
        self._place(expert)

    def drop(self, expert_id: str) -> None:
        self._experts.pop(expert_id, None)
        self._runtimes.pop(expert_id, None)

    def has_expert(self, expert_id: str) -> bool:
        return expert_id in self._experts

    def memory_service(self, expert_id: str) -> MemoryService:
        return self._memory_for(expert_id)

    async def open_run(self, message: InboundMessage) -> None:
        if not message.content.strip():
            raise ConfigError("消息不能为空")
        if message.session_id in self._running:
            raise ConfigError("该会话正在回复，请先停止")
        async with self._database.acquire() as connection:
            session = await get_session(connection, message.session_id)
            if session is None or session.user_id != message.user_id:
                raise ConfigError("会话不存在")
            record = await get_expert(connection, session.expert_id)
        if record is None or record.status == "deleted":
            raise ConfigError("专家不存在")
        if record.status == "disabled":
            raise ConfigError("该专家已停用")
        if record.model_id is None:
            raise ConfigError("专家尚未绑定模型")
        expert = Expert.from_record(record)
        runtime = self._runtime_for(expert)
        self._experts[expert.id] = expert
        self._running[message.session_id] = _Run(stop=asyncio.Event(), runtime=runtime)

    def release(self, session_id: str) -> None:
        """结束一次运行。定时任务超时或取消时调用，避免会话一直占着。"""
        run = self._running.pop(session_id, None)
        if run is not None:
            run.stop.set()

    def request_stop(self, session_id: str) -> bool:
        run = self._running.get(session_id)
        if run is None:
            return False
        run.stop.set()
        return True

    async def stream(self, message: InboundMessage) -> AsyncIterator[StreamEvent]:
        run = self._running.get(message.session_id)
        if run is None:
            raise ConfigError("会话不存在")
        # 生成循环放在独立后台任务里：即使客户端断开 SSE（关页面、网络中断），
        # 回复仍会完整生成并落库，下次打开会话可见——不丢回复。
        queue: asyncio.Queue[StreamEvent | None] = asyncio.Queue()

        async def produce() -> None:
            try:
                async for event in run.runtime.process(message, run.stop):
                    queue.put_nowait(event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("生成循环异常：%s", type(exc).__name__)
            finally:
                queue.put_nowait(None)
                self._running.pop(message.session_id, None)

        producer = asyncio.create_task(produce())
        self._tasks.add(producer)
        producer.add_done_callback(self._tasks.discard)
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield event
        finally:
            # 消费端断开时不再拉取；后台任务继续完成生成与落库。
            # 用户主动停止仍走 run.stop 事件，与断开是两条路径。
            pass

    async def drain(self) -> None:
        while self._tasks:
            pending = list(self._tasks)
            await asyncio.gather(*pending, return_exceptions=True)

    def _place(self, expert: Expert) -> None:
        self._experts[expert.id] = expert
        if expert.status in _RUNNABLE:
            self._runtimes[expert.id] = self._make_runtime(expert)
            return
        self._runtimes.pop(expert.id, None)

    def _runtime_for(self, expert: Expert) -> AgentRuntime:
        current = self._runtimes.get(expert.id)
        if current is None or current.expert != expert:
            current = self._make_runtime(expert)
            self._runtimes[expert.id] = current
        return current

    def _make_runtime(self, expert: Expert) -> AgentRuntime:
        return AgentRuntime(
            expert=expert,
            database=self._database,
            runner=self._runner,
            assembler=self._assembler,
            on_extract=self._spawn_extract,
            bus=self._bus,
            agents_dir=self._settings.agents_dir,
        )

    def _spawn_extract(
        self,
        expert_id: str,
        model_id: str,
        user_text: str,
        assistant_text: str,
    ) -> None:
        memory = self._memory_for(expert_id)
        task = asyncio.create_task(
            extract_and_store(self._runner, memory, model_id, user_text, assistant_text)
        )
        self._tasks.add(task)
        task.add_done_callback(self._finish_extract)

    def _finish_extract(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        if task.cancelled():
            return
        error = task.exception()
        if error is not None:
            logger.error("记忆抽取任务失败：%s", type(error).__name__)
