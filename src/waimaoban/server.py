"""装配配置、控制面数据库与 HTTP API。"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from waimaoban import __version__
from waimaoban.agent import ContextAssembler, MemoryContextSource, Processor
from waimaoban.api import (
    approvals_router,
    audit_router,
    auth_router,
    channels_router,
    cron_router,
    experts_router,
    health_router,
    inquiries_router,
    kb_router,
    kuajing_flow_router,
    kuajing_router,
    mcp_router,
    models_router,
    profiles_router,
    sessions_router,
    skills_router,
    trade_flow_router,
    trade_router,
    users_router,
)
from waimaoban.api.jwt_tokens import ensure_jwt_secret
from waimaoban.channels import ChannelManager
from waimaoban.config import ensure_dirs, load_settings
from waimaoban.cron import CronService
from waimaoban.db import Database, admin_exists, migrate
from waimaoban.errors import (
    ApprovalTimeoutError,
    AuthError,
    ChannelError,
    ConfigError,
    LebanError,
    ProfileError,
    StorageError,
    ToolDeniedError,
    error_to_message,
)
from waimaoban.kb import KnowledgeService
from waimaoban.kuajing.service import KuajingService
from waimaoban.llm import (
    LLMAuthError,
    LLMError,
    LLMProtocolError,
    LLMRateLimitError,
    LLMRunner,
)
from waimaoban.llm.base import LLMMessage
from waimaoban.mcp import McpService
from waimaoban.memory import MemoryService
from waimaoban.profiles import load_registry
from waimaoban.skills import SkillService
from waimaoban.tools import ToolBus, ToolGuard, ToolRegistry, register_builtins
from waimaoban.tools.redact import redact_messages
from waimaoban.trade import install_bundled, seed_knowledge
from waimaoban.web import mount_dashboard

logger = logging.getLogger("waimaoban")


def _configure_logging(level: str) -> None:
    logger.setLevel(level.upper())
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    try:
        settings = load_settings()
    except ValidationError as exc:
        logger.error("配置校验失败：%s", exc)
        raise ConfigError("配置无效，请检查环境变量 WAIMAOBAN_* 与 config.json") from exc
    _configure_logging(settings.log_level)
    await asyncio.to_thread(ensure_dirs, settings)
    app.state.jwt_secret = await asyncio.to_thread(ensure_jwt_secret, settings)
    database = Database(settings)
    await database.connect()
    app.state.settings = settings
    app.state.db = database
    app.state.profiles = load_registry(settings.data_dir / "profiles")
    try:
        applied = await migrate(database)
        if applied:
            logger.info("启动时已应用迁移：%s", "、".join(applied))
        if not await _has_admin(database):
            logger.warning("尚未创建管理员，请先运行 waimaoban init")
        runner = LLMRunner(database, settings)

        async def _redact(messages: list[LLMMessage]) -> tuple[list[LLMMessage], int]:
            return redact_messages(messages)

        runner.set_redactor(_redact)
        app.state.llm_runner = runner

        def memory_for(expert_id: str) -> MemoryService:
            return MemoryService(database, settings, expert_id)

        registry = ToolRegistry()
        guard = ToolGuard(settings.data_dir / "security" / "tool_guard" / "rules.json")
        await asyncio.to_thread(guard.load)
        register_builtins(registry, memory_for, guard)
        mcp_service = McpService(database, settings)
        bus = ToolBus(registry, database, guard, mcp_service)
        await bus.expire_open()
        skills = SkillService(database, settings, registry)
        await skills.reload()
        await install_bundled(database, settings, skills)
        knowledge = KnowledgeService(database, settings, runner)
        await knowledge.startup()
        await seed_knowledge(database, settings, knowledge)
        await mcp_service.startup()
        app.state.tools = registry
        app.state.tool_bus = bus
        app.state.skills = skills
        app.state.kb = knowledge
        app.state.mcp = mcp_service
        processor = Processor(
            database,
            settings,
            runner,
            ContextAssembler(MemoryContextSource(memory_for, skills, knowledge)),
            memory_for,
            bus,
        )
        await processor.recover()
        await processor.load_active()
        app.state.processor = processor
        cron_service = CronService(database, settings, processor, runner)
        await cron_service.startup()
        app.state.cron = cron_service
        channels = ChannelManager(database, settings)
        await channels.startup()
        app.state.channels = channels
        app.state.kuajing = KuajingService(database, settings)
        logger.info("外贸伴已启动，监听 %s:%s", settings.host, settings.port)
        yield
    finally:
        knowledge_service = getattr(app.state, "kb", None)
        if isinstance(knowledge_service, KnowledgeService):
            await knowledge_service.shutdown()
        mcp_active = getattr(app.state, "mcp", None)
        if isinstance(mcp_active, McpService):
            await mcp_active.shutdown()
        cron_active = getattr(app.state, "cron", None)
        if isinstance(cron_active, CronService):
            await cron_active.shutdown()
        channel_active = getattr(app.state, "channels", None)
        if isinstance(channel_active, ChannelManager):
            await channel_active.shutdown()
        active = getattr(app.state, "processor", None)
        if isinstance(active, Processor):
            await active.drain()
        await database.close()


async def _has_admin(database: Database) -> bool:
    async with database.acquire() as connection:
        return await admin_exists(connection)


def _classify_error(exc: LebanError) -> tuple[int, str]:
    if isinstance(exc, AuthError):
        if exc.status_code == 403:
            return 403, "forbidden"
        if exc.status_code == 404:
            return 404, "not_found"
        return 401, "unauthorized"
    if isinstance(exc, LLMAuthError):
        return 400, "llm_auth"
    if isinstance(exc, LLMRateLimitError):
        return 429, "llm_rate_limit"
    if isinstance(exc, LLMProtocolError):
        return 502, "llm_protocol"
    if isinstance(exc, LLMError):
        return 502, "llm_error"
    if isinstance(exc, ToolDeniedError):
        return 403, "tool_denied"
    if isinstance(exc, ApprovalTimeoutError):
        return 403, "approval_timeout"
    if isinstance(exc, StorageError):
        return 500, "storage_error"
    if isinstance(exc, ConfigError):
        return 400, "config_error"
    if isinstance(exc, ChannelError):
        return 400, "channel_error"
    if isinstance(exc, ProfileError):
        return exc.status_code, exc.code
    return 500, "internal_error"


async def _leban_error(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, LebanError):
        return JSONResponse(
            status_code=500,
            content={"code": "internal_error", "message": error_to_message(exc)},
        )
    status, code = _classify_error(exc)
    logger.warning("请求失败：%s", exc.message)
    return JSONResponse(status_code=status, content={"code": code, "message": exc.message})


async def _invalid_request(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):
        return JSONResponse(
            status_code=500,
            content={"code": "internal_error", "message": error_to_message(exc)},
        )
    return JSONResponse(
        status_code=422,
        content={"code": "validation_error", "message": "请求参数无效"},
    )


async def _unhandled_exception(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("未处理的异常")
    return JSONResponse(
        status_code=500,
        content={"code": "internal_error", "message": error_to_message(exc)},
    )


def create_app() -> FastAPI:
    app = FastAPI(title="外贸伴", version=__version__, lifespan=lifespan)
    app.include_router(health_router, prefix="/api")
    app.include_router(auth_router, prefix="/api")
    app.include_router(users_router, prefix="/api")
    app.include_router(audit_router, prefix="/api")
    app.include_router(models_router, prefix="/api")
    app.include_router(experts_router, prefix="/api")
    app.include_router(sessions_router, prefix="/api")
    app.include_router(approvals_router, prefix="/api")
    app.include_router(skills_router, prefix="/api")
    app.include_router(kb_router, prefix="/api")
    app.include_router(mcp_router, prefix="/api")
    app.include_router(cron_router, prefix="/api")
    app.include_router(channels_router, prefix="/api")
    app.include_router(inquiries_router, prefix="/api")
    app.include_router(profiles_router, prefix="/api")
    app.include_router(trade_flow_router, prefix="/api")
    app.include_router(kuajing_flow_router, prefix="/api")
    app.include_router(trade_router, prefix="/api")
    app.include_router(kuajing_router, prefix="/api")
    app.add_exception_handler(LebanError, _leban_error)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(Exception, _unhandled_exception)
    mount_dashboard(app)
    return app


app = create_app()
