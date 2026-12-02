"""通道接口：限流、退避，以及连续失败后停用。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from waimaoban.channels import FAIL_LIMIT, RESERVED_MESSAGE, RateGate, retry_delay
from waimaoban.channels.base import RATE_MESSAGE, ReservedTransport
from waimaoban.channels.manager import ChannelManager
from waimaoban.config import ensure_dirs, load_settings
from waimaoban.db import Database, create_admin, migrate
from waimaoban.db.channels import ChannelRecord
from waimaoban.errors import ChannelError


def test_rate_gate_stops_at_ten() -> None:
    gate = RateGate()
    for _ in range(10):
        assert gate.allow("user", 100)
    assert gate.allow("user", 100) is False
    assert gate.allow("user", 160) is True


def test_retry_curve_caps_at_sixty() -> None:
    assert retry_delay(1) == 1
    assert retry_delay(7) == 60
    assert retry_delay(20) == 60


async def test_reserved_transport_fails_closed() -> None:
    transport = ReservedTransport()
    with pytest.raises(ChannelError, match=RESERVED_MESSAGE):
        await transport.connect()


async def test_ten_failures_disable_channel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    settings = load_settings()
    await asyncio.to_thread(ensure_dirs, settings)
    database = Database(settings)
    await database.connect()
    try:
        await migrate(database)
        async with database.acquire() as connection:
            await create_admin(connection, "admin", "Admin1234")
        manager = ChannelManager(database, settings)

        class Boom:
            async def connect(self) -> None:
                raise ChannelError("连不上")

            async def send(self, text: str) -> None:
                _ = text
                raise ChannelError("连不上")

            async def aclose(self) -> None:
                return None

        manager.bind_transport("telegram", lambda _record: Boom())
        async with database.acquire() as connection:
            from waimaoban.db.users import get_admin_id

            owner = await get_admin_id(connection)
        assert owner is not None
        from waimaoban.db.experts import ExpertRecord, insert_expert

        expert = ExpertRecord(
            id="expert-1",
            owner_id=owner,
            name="助手",
            soul_md="",
            persona="general",
            model_id=None,
            workspace_path="agents/expert-1",
            shared=False,
            status="active",
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
        async with database.acquire() as connection:
            await insert_expert(connection, expert)
        created = await manager.create(owner, expert.id, "telegram", "")
        latest = created
        for _ in range(FAIL_LIMIT):
            latest = await manager.attempt(created.id)
        assert latest.status == "disabled"
        assert latest.fail_count == FAIL_LIMIT
        assert latest.last_error == "连不上"
    finally:
        await database.close()


def test_channel_record_shape() -> None:
    record = ChannelRecord(
        id="1",
        type="telegram",
        expert_id="e",
        credential_ref="",
        status="configuring",
        owner_id="u",
        last_error=RESERVED_MESSAGE,
        fail_count=0,
        created_at="",
        updated_at="",
    )
    assert record.type == "telegram"
    assert RATE_MESSAGE
