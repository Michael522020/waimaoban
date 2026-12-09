"""连接池自愈：被取消打断的查询不能把坏连接放回池子。

aiomysql 在读包期间收到 CancelledError 会调用 ``_close_on_cancel()``，
直接关掉底层 socket 并标记 "Cancelled during execution"。这条连接已经
不可复用，池子必须丢弃并重建，否则下一个借到它的请求会抛 InterfaceError。
生产环境里 cron 任务 5 分钟超时就是这条路径。
"""

from __future__ import annotations

import asyncio

import pytest

from waimaoban.config import load_settings
from waimaoban.db import Database


async def _open() -> Database:
    database = Database(load_settings())
    await database.connect()
    return database


@pytest.mark.parametrize("pool_size", [1])
async def test_cancelled_query_does_not_poison_the_pool(pool_size: int) -> None:
    """池里只有一条连接时，取消后的自愈最容易暴露问题。"""
    database = Database(load_settings(), pool_size=pool_size)
    await database.connect()
    try:
        with pytest.raises(TimeoutError):
            async with database.acquire() as connection:
                await asyncio.wait_for(connection.execute("SELECT SLEEP(?)", (5,)), 0.05)

        # 归还后再借出：必须是可用连接，而不是被取消毒化的那条。
        async with database.acquire() as connection:
            cursor = await connection.execute("SELECT 1")
            row = await cursor.fetchone()
        assert row is not None
        assert row[0] == 1
    finally:
        await database.close()


async def test_dropped_connection_is_replaced() -> None:
    """服务端主动断连（wait_timeout）后，池子同样要换新。"""
    database = await _open()
    try:
        async with database.acquire() as connection:
            connection.close()
            assert connection.closed

        async with database.acquire() as connection:
            cursor = await connection.execute("SELECT 1")
            row = await cursor.fetchone()
        assert row is not None
        assert row[0] == 1
    finally:
        await database.close()


async def test_pool_keeps_its_size_after_failures() -> None:
    """重建失败也不能让池子缩水，否则后续 acquire 会永久阻塞。"""
    database = Database(load_settings(), pool_size=2)
    await database.connect()
    try:
        for _ in range(3):
            async with database.acquire() as connection:
                connection.close()
            async with database.acquire() as connection:
                assert connection.closed is False
        assert database.size == 2
    finally:
        await database.close()
