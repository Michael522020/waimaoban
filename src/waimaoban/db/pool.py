"""MySQL 连接池（aiomysql）。连接只由 server 或 CLI 创建后注入。

对外暴露的 ``Database`` 接口与旧版一致：``acquire()`` 返回兼容 aiosqlite
风格的 Connection（见 db/mysql_compat.py），业务仓储无需改动。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

import aiomysql

from waimaoban.config import Settings
from waimaoban.db.mysql_compat import Connection
from waimaoban.errors import StorageError

logger = logging.getLogger(__name__)


class Database:
    """固定大小的 aiomysql 连接池。

    连接可能因为三种原因失效：查询被取消（aiomysql 在读包期间收到
    CancelledError 会直接关掉 socket）、服务端 ``wait_timeout`` 断连、
    网络抖动。坏连接**不能**放回池子——下一个借到它的请求会抛
    ``InterfaceError``，整条业务链跟着挂。池子必须自愈：检出坏连接就
    丢弃并重建，同时保持容量不变，否则并发请求会永久阻塞在 ``get()``。
    """

    def __init__(self, settings: Settings, *, pool_size: int | None = None) -> None:
        self.settings = settings
        self._pool_size = pool_size or settings.mysql_pool_size
        if self._pool_size < 1:
            raise StorageError("数据库连接池大小至少为 1")
        self._pool: asyncio.Queue[Connection] | None = None
        self._connections: list[Connection] = []

    @property
    def size(self) -> int:
        """当前仍在跟踪的连接数（正常情况下等于池大小）。"""
        return len(self._connections)

    async def __aenter__(self) -> Database:
        await self.connect()
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.close()

    async def connect(self) -> None:
        if self._connections:
            raise StorageError("数据库连接池已打开")
        self._pool = asyncio.Queue()
        try:
            for _ in range(self._pool_size):
                connection = await self._open()
                self._pool.put_nowait(connection)
        except aiomysql.Error as exc:
            await self.close()
            raise StorageError(
                f"无法连接 MySQL（{self.settings.mysql_user}@{self.settings.mysql_host}:"
                f"{self.settings.mysql_port}/{self.settings.mysql_database}）：{exc}"
            ) from exc
        except Exception:
            await self.close()
            raise
        logger.info(
            "MySQL 连接池已打开：%s@%s:%s/%s（%s 条连接）",
            self.settings.mysql_user,
            self.settings.mysql_host,
            self.settings.mysql_port,
            self.settings.mysql_database,
            self._pool_size,
        )

    async def close(self) -> None:
        connections = list(self._connections)
        self._connections.clear()
        self._pool = None
        for connection in connections:
            connection.close()  # aiomysql 的 close 是同步方法

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[Connection]:
        pool = self._pool
        if pool is None:
            raise StorageError("数据库连接池尚未打开")
        connection = await self._checkout(pool)
        try:
            yield connection
        finally:
            await self._checkin(pool, connection)

    async def _open(self) -> Connection:
        """建一条新连接并完成会话级初始化，登记进 ``_connections``。"""
        raw = await aiomysql.connect(
            host=self.settings.mysql_host,
            port=self.settings.mysql_port,
            user=self.settings.mysql_user,
            password=self.settings.mysql_password,
            db=self.settings.mysql_database,
            autocommit=True,
            charset="utf8mb4",
        )
        try:
            await self._prepare_connection(raw)
        except Exception:
            raw.close()  # aiomysql 的 close 是同步方法
            raise
        connection = Connection(raw)
        self._connections.append(connection)
        return connection

    async def _checkout(self, pool: asyncio.Queue[Connection]) -> Connection:
        """借出一条可用连接；遇到坏连接就丢弃重建。"""
        while True:
            connection = await pool.get()
            if not connection.closed:
                return connection
            try:
                fresh = await self._open()
            except asyncio.CancelledError:
                pool.put_nowait(connection)
                raise
            except Exception as exc:
                # 重建失败也必须保住容量：把坏连接放回去，下次再试，
                # 否则池子会越用越小，最终并发请求全部卡死在 get()。
                logger.warning("MySQL 连接重建失败：%s", exc)
                pool.put_nowait(connection)
                raise StorageError("MySQL 连接已断开且无法重建") from exc
            self._forget(connection)
            return fresh

    async def _checkin(self, pool: asyncio.Queue[Connection], connection: Connection) -> None:
        """归还连接；用坏的换一条新的补位，保持池子容量。"""
        if not connection.closed:
            pool.put_nowait(connection)
            return
        logger.warning("丢弃一条已断开的 MySQL 连接并重建")
        try:
            fresh = await self._open()
        except asyncio.CancelledError:
            pool.put_nowait(connection)
            raise
        except Exception as exc:
            logger.warning("MySQL 连接重建失败：%s", exc)
            pool.put_nowait(connection)
            return
        self._forget(connection)
        pool.put_nowait(fresh)

    def _forget(self, connection: Connection) -> None:
        with suppress(ValueError):
            self._connections.remove(connection)

    async def _prepare_connection(self, raw: aiomysql.Connection) -> None:
        # 外键与 sql_mode 按会话设置；autocommit 已在 connect 时开启。
        async with raw.cursor() as cursor:
            await cursor.execute("SET SESSION FOREIGN_KEY_CHECKS = 1")
            await cursor.execute("SET SESSION sql_mode = 'STRICT_ALL_TABLES'")
