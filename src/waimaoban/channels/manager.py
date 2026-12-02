"""通道管理。只保存登记并走接口，不启动 Telegram 或微信进程。"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from waimaoban.channels.base import (
    FAIL_LIMIT,
    RATE_MESSAGE,
    RESERVED_MESSAGE,
    ChannelTransport,
    RateGate,
    retry_delay,
)
from waimaoban.config import Settings, delete_secret, write_secret
from waimaoban.db import Database
from waimaoban.db.channels import (
    ChannelRecord,
    delete_channel,
    get_channel,
    insert_channel,
    list_channels,
    update_channel,
)
from waimaoban.db.cron import NotificationRecord, insert_notification
from waimaoban.db.experts import get_expert
from waimaoban.errors import ChannelError, ConfigError

_TYPES = frozenset({"telegram", "wechat"})
TransportFactory = Callable[[ChannelRecord], ChannelTransport]


class ChannelManager:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._database = database
        self._settings = settings
        self._factories: dict[str, TransportFactory] = {}
        self._gate = RateGate()
        self._closed = False

    def bind_transport(self, kind: str, factory: TransportFactory) -> None:
        """测试或未来驱动在这里登记。未登记的类型保持接口占位。"""
        if kind not in _TYPES:
            raise ConfigError("通道类型只支持 telegram 或 wechat")
        self._factories[kind] = factory

    async def startup(self) -> None:
        self._closed = False
        async with self._database.acquire() as connection:
            records = await list_channels(connection, None)
        for record in records:
            if record.status == "disabled":
                continue
            if record.type not in self._factories:
                await self._store(record, status="configuring", error=RESERVED_MESSAGE, fails=0)
                continue
            await self.attempt(record.id)

    async def shutdown(self) -> None:
        self._closed = True

    async def list_channels(self, owner_id: str | None) -> list[ChannelRecord]:
        async with self._database.acquire() as connection:
            return await list_channels(connection, owner_id)

    async def visible(self, channel_id: str, owner_id: str | None) -> ChannelRecord | None:
        async with self._database.acquire() as connection:
            record = await get_channel(connection, channel_id)
        if record is None:
            return None
        if owner_id is not None and record.owner_id != owner_id:
            return None
        return record

    async def create(
        self,
        owner_id: str,
        expert_id: str,
        kind: str,
        credential: str,
    ) -> ChannelRecord:
        if kind not in _TYPES:
            raise ConfigError("通道类型只支持 telegram 或 wechat")
        async with self._database.acquire() as connection:
            expert = await get_expert(connection, expert_id)
        if expert is None or expert.owner_id != owner_id:
            raise ConfigError("专家不存在")
        channel_id = str(uuid.uuid4())
        ref = ""
        if credential.strip():
            ref = await asyncio.to_thread(
                write_secret,
                self._settings,
                f"channels/{channel_id}.credential",
                credential.strip(),
            )
        now = datetime.now(UTC).isoformat()
        record = ChannelRecord(
            id=channel_id,
            type=kind,
            expert_id=expert_id,
            credential_ref=ref,
            status="configuring",
            owner_id=expert.owner_id,
            last_error=RESERVED_MESSAGE,
            fail_count=0,
            created_at=now,
            updated_at=now,
        )
        async with self._database.acquire() as connection:
            await insert_channel(connection, record)
        return record

    async def set_enabled(self, record: ChannelRecord, enabled: bool) -> ChannelRecord:
        if not enabled:
            return await self._store(record, status="disabled", error="", fails=record.fail_count)
        if record.type not in self._factories:
            return await self._store(record, status="configuring", error=RESERVED_MESSAGE, fails=0)
        return await self.attempt(record.id)

    async def remove(self, record: ChannelRecord) -> None:
        if record.credential_ref:
            await asyncio.to_thread(delete_secret, self._settings, record.credential_ref)
        async with self._database.acquire() as connection:
            await delete_channel(connection, record.id)

    async def test(self, record: ChannelRecord, text: str) -> dict[str, object]:
        body = text.strip() or "测试消息"
        delivered = await self._deliver(record, body)
        return {"delivered": delivered, "message": RESERVED_MESSAGE if not delivered else "已发送"}

    async def notify(
        self,
        user_id: str,
        title: str,
        body: str,
        *,
        level: str = "info",
        expert_id: str = "",
    ) -> bool:
        """没有已连接的 IM 时写入通知表。返回是否通过通道发出。"""
        note = NotificationRecord(
            id=str(uuid.uuid4()),
            user_id=user_id,
            job_id="",
            expert_id=expert_id,
            title=title,
            body=body,
            level=level if level in {"info", "error"} else "info",
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_notification(connection, note)
            records = await list_channels(connection, user_id)
        delivered = False
        for record in records:
            if record.status != "connected":
                continue
            if await self._deliver(record, f"{title}\n{body}"):
                delivered = True
        return delivered

    def allow_inbound(self, user_key: str, now: float) -> None:
        if not self._gate.allow(user_key, now):
            raise ChannelError(RATE_MESSAGE)

    async def attempt(self, channel_id: str) -> ChannelRecord:
        async with self._database.acquire() as connection:
            record = await get_channel(connection, channel_id)
        if record is None:
            raise ConfigError("通道不存在")
        factory = self._factories.get(record.type)
        if factory is None:
            return await self._store(record, status="configuring", error=RESERVED_MESSAGE, fails=0)
        transport = factory(record)
        try:
            await transport.connect()
        except ChannelError as exc:
            fails = record.fail_count + 1
            status = "disabled" if fails >= FAIL_LIMIT else "reconnecting"
            return await self._store(record, status=status, error=exc.message, fails=fails)
        except Exception as exc:
            fails = record.fail_count + 1
            status = "disabled" if fails >= FAIL_LIMIT else "reconnecting"
            _ = exc
            return await self._store(record, status=status, error=RESERVED_MESSAGE, fails=fails)
        finally:
            await transport.aclose()
        return await self._store(record, status="connected", error="", fails=0)

    def next_delay(self, record: ChannelRecord) -> int:
        return retry_delay(record.fail_count)

    async def _deliver(self, record: ChannelRecord, text: str) -> bool:
        factory = self._factories.get(record.type)
        if factory is None or record.status != "connected":
            return False
        transport = factory(record)
        try:
            await transport.send(text)
        except ChannelError:
            return False
        finally:
            await transport.aclose()
        return True

    async def _store(
        self,
        record: ChannelRecord,
        *,
        status: str,
        error: str,
        fails: int,
    ) -> ChannelRecord:
        updated = ChannelRecord(
            id=record.id,
            type=record.type,
            expert_id=record.expert_id,
            credential_ref=record.credential_ref,
            status=status,
            owner_id=record.owner_id,
            last_error=error,
            fail_count=fails,
            created_at=record.created_at,
            updated_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await update_channel(connection, updated)
        return updated
