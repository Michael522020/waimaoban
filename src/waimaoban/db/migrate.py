"""迁移框架。已应用的脚本不会再次执行；表结构变更必须新增脚本。"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from importlib.resources import files
from importlib.resources.abc import Traversable

from waimaoban.db.pool import Database
from waimaoban.errors import StorageError

logger = logging.getLogger(__name__)


def _migration_files() -> list[Traversable]:
    root = files("waimaoban.db").joinpath("migrations")
    if not root.is_dir():
        raise StorageError("找不到数据库迁移目录")
    scripts = [item for item in root.iterdir() if item.name.endswith(".sql")]
    if not scripts:
        raise StorageError("找不到数据库迁移脚本")
    return sorted(scripts, key=lambda item: item.name)


async def migrate(database: Database) -> list[str]:
    """按文件名顺序应用未执行的 SQL。返回本次新应用的版本名。"""
    scripts = _migration_files()
    applied_now: list[str] = []
    async with database.acquire() as connection:
        await connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version VARCHAR(64) PRIMARY KEY,
                applied_at VARCHAR(64) NOT NULL
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
            """
        )
        await connection.commit()
        cursor = await connection.execute("SELECT version FROM schema_migrations")
        rows = await cursor.fetchall()
        applied = {str(row[0]) for row in rows}
        for script in scripts:
            version = script.name.removesuffix(".sql")
            if version in applied:
                continue
            sql = script.read_text(encoding="utf-8")
            await connection.executescript(sql)
            await connection.execute(
                "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                (version, datetime.now(UTC).isoformat()),
            )
            await connection.commit()
            applied_now.append(version)
            logger.info("已应用数据库迁移：%s", version)
    return applied_now
