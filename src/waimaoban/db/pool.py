"""MySQL 连接池（aiomysql）。连接只由 server 或 CLI 创建后注入。

对外暴露的 ``Database`` 接口与旧版一致：``acquire()`` 返回兼容 aiosqlite
风格的 Connection（见 db/mysql_compat.py），业务仓储无需改动。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import aiomysql

from waimaoban.config import Settings
from waimaoban.db.mysql_compat import Connection
from waimaoban.errors import StorageError

logger = logging.getLogger(__name__)


class Database:
    """固定大小的 aiomysql 连接池。"""

    def __init__(self, settings: Settings, *, pool_size: int | None = None) -> None:
        self.settings = settings
        self._pool_size = pool_size or settings.mysql_pool_size
        if self._pool_size < 1:
            raise StorageError("数据库连接池大小至少为 1")
        self._pool: asyncio.Queue[Connection] | None = None
        self._connections: list[Connection] = []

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
                    connection = Connection(raw)
                except Exception:
                    raw.close()  # aiomysql 的 close 是同步方法
                    raise
                self._connections.append(connection)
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
        connection = await pool.get()
        try:
            yield connection
        finally:
            pool.put_nowait(connection)

    async def _prepare_connection(self, raw: aiomysql.Connection) -> None:
        # 外键与 sql_mode 按会话设置；autocommit 已在 connect 时开启。
        async with raw.cursor() as cursor:
            await cursor.execute("SET SESSION FOREIGN_KEY_CHECKS = 1")
            await cursor.execute("SET SESSION sql_mode = 'STRICT_ALL_TABLES'")
