"""用户读写与删除级联。"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import aiosqlite

from waimaoban.errors import ConfigError, StorageError
from waimaoban.passwords import hash_password, validate_username

_ROLES = frozenset({"admin", "user"})


@dataclass(frozen=True)
class UserRecord:
    id: str
    username: str
    role: str
    created_at: str
    preferences_json: str = ""


def _user(row: aiosqlite.Row) -> UserRecord:
    return UserRecord(
        id=str(row["id"]),
        username=str(row["username"]),
        role=str(row["role"]),
        created_at=str(row["created_at"]),
        preferences_json=_optional_text(row, "preferences_json"),
    )


def _optional_text(row: aiosqlite.Row, key: str) -> str:
    """读取可空文本列；列不存在时返回空字符串（兼容旧库）。"""
    try:
        value = row[key]
    except (IndexError, KeyError):
        return ""
    return "" if value is None else str(value)


async def get_admin_id(connection: aiosqlite.Connection) -> str | None:
    cursor = await connection.execute(
        "SELECT id FROM users WHERE role = 'admin' ORDER BY created_at LIMIT 1"
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return str(row["id"])


async def admin_exists(connection: aiosqlite.Connection) -> bool:
    cursor = await connection.execute(
        "SELECT 1 FROM users WHERE role = 'admin' LIMIT 1"
    )
    row = await cursor.fetchone()
    return row is not None


async def count_admins(connection: aiosqlite.Connection) -> int:
    cursor = await connection.execute("SELECT COUNT(*) AS total FROM users WHERE role = 'admin'")
    row = await cursor.fetchone()
    if row is None:
        return 0
    return int(row["total"])


async def create_admin(
    connection: aiosqlite.Connection,
    username: str,
    password: str,
) -> str:
    return await insert_user(connection, username, password, "admin")


async def insert_user(
    connection: aiosqlite.Connection,
    username: str,
    password: str,
    role: str,
) -> str:
    name = validate_username(username)
    if role not in _ROLES:
        raise ConfigError("用户角色无效")
    password_hash = await asyncio.to_thread(hash_password, password)
    user_id = str(uuid.uuid4())
    try:
        await connection.execute(
            """
            INSERT INTO users (id, username, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, name, password_hash, role, datetime.now(UTC).isoformat()),
        )
        await connection.commit()
    except sqlite3.IntegrityError as exc:
        raise ConfigError("用户名已存在") from exc
    return user_id


async def get_user(connection: aiosqlite.Connection, user_id: str) -> UserRecord | None:
    cursor = await connection.execute(
        "SELECT id, username, role, created_at FROM users WHERE id = ?",
        (user_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _user(row)


async def get_user_with_password(
    connection: aiosqlite.Connection,
    username: str,
) -> tuple[UserRecord, str] | None:
    cursor = await connection.execute(
        "SELECT id, username, role, created_at, password_hash FROM users WHERE username = ?",
        (username,),
    )
    row = await cursor.fetchone()
    if row is None:
        return None
    return _user(row), str(row["password_hash"])


async def list_users(connection: aiosqlite.Connection) -> list[UserRecord]:
    cursor = await connection.execute(
        "SELECT id, username, role, created_at FROM users ORDER BY created_at, id"
    )
    rows = await cursor.fetchall()
    return [_user(row) for row in rows]


async def update_user(
    connection: aiosqlite.Connection,
    user_id: str,
    *,
    role: str | None = None,
    password: str | None = None,
) -> None:
    fields: list[str] = []
    values: list[object] = []
    if role is not None:
        if role not in _ROLES:
            raise ConfigError("用户角色无效")
        fields.append("role = ?")
        values.append(role)
    if password is not None:
        fields.append("password_hash = ?")
        values.append(await asyncio.to_thread(hash_password, password))
    if not fields:
        return
    values.append(user_id)
    await connection.execute(
        f"UPDATE users SET {', '.join(fields)} WHERE id = ?",
        tuple(values),
    )
    await connection.commit()


async def read_preferences(connection: aiosqlite.Connection, user_id: str) -> dict[str, object]:
    """读取用户偏好字典；无偏好或解析失败返回空字典。"""
    cursor = await connection.execute(
        "SELECT preferences_json FROM users WHERE id = ?",
        (user_id,),
    )
    row = await cursor.fetchone()
    if row is None:
        return {}
    raw = _optional_text(row, "preferences_json")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def write_preferences(
    connection: aiosqlite.Connection,
    user_id: str,
    preferences: dict[str, object],
) -> None:
    """整体覆盖用户偏好。"""
    await connection.execute(
        "UPDATE users SET preferences_json = ? WHERE id = ?",
        (json.dumps(preferences, ensure_ascii=False), user_id),
    )
    await connection.commit()


async def set_profile_preference(
    connection: aiosqlite.Connection,
    user_id: str,
    profile_id: str,
) -> None:
    """把用户默认工作台写入偏好（保留其它偏好键）。"""
    preferences = await read_preferences(connection, user_id)
    preferences["profile"] = profile_id
    await write_preferences(connection, user_id, preferences)


async def delete_user_cascade(connection: aiosqlite.Connection, user_id: str) -> list[str]:
    """删除用户及其专家、会话、记忆。返回被删除的专家 id。"""
    # 写事务立即取写锁，避免 WAL 下并发写升级锁时死锁。
    await connection.execute("BEGIN IMMEDIATE")
    try:
        cursor = await connection.execute(
            "SELECT id, role FROM users WHERE id = ?",
            (user_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            await connection.rollback()
            raise ConfigError("用户不存在")
        if str(row["role"]) == "admin" and await count_admins(connection) <= 1:
            await connection.rollback()
            raise ConfigError("不能删除最后一个管理员")
        expert_cursor = await connection.execute(
            "SELECT id FROM experts WHERE owner_id = ?",
            (user_id,),
        )
        expert_rows = await expert_cursor.fetchall()
        expert_ids = [str(item["id"]) for item in expert_rows]
        await connection.execute(
            """
            DELETE FROM messages
            WHERE session_id IN (
                SELECT id FROM sessions
                WHERE user_id = ? OR expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            )
            """,
            (user_id, user_id),
        )
        await connection.execute(
            """
            DELETE FROM memories
            WHERE expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute(
            """
            DELETE FROM sessions
            WHERE user_id = ? OR expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            """,
            (user_id, user_id),
        )
        await connection.execute(
            """
            DELETE FROM channels
            WHERE expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute(
            """
            DELETE FROM radar_reports_fts
            WHERE card_id IN (SELECT id FROM radar_cards WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute(
            """
            DELETE FROM radar_signals
            WHERE card_id IN (SELECT id FROM radar_cards WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute("DELETE FROM radar_cards WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM media_assets WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM video_usage WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM notifications WHERE user_id = ?", (user_id,))
        await connection.execute(
            """
            DELETE FROM cron_jobs
            WHERE expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
               OR owner_id = ?
            """,
            (user_id, user_id),
        )
        await connection.execute("DELETE FROM inquiries WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM skills WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM approvals WHERE user_id = ?", (user_id,))
        await connection.execute(
            """
            DELETE FROM kb_chunks
            WHERE doc_id IN (SELECT id FROM kb_docs WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute("DELETE FROM kb_docs WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM knowledge_bases WHERE owner_id = ?", (user_id,))
        await connection.execute(
            """
            DELETE FROM mcp_bindings
            WHERE expert_id IN (SELECT id FROM experts WHERE owner_id = ?)
            """,
            (user_id,),
        )
        await connection.execute("DELETE FROM mcp_servers WHERE owner_id = ?", (user_id,))
        await connection.execute(
            "UPDATE audit_log SET user_id = NULL WHERE user_id = ?",
            (user_id,),
        )
        await connection.execute("DELETE FROM experts WHERE owner_id = ?", (user_id,))
        await connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
        await connection.commit()
    except ConfigError:
        raise
    except Exception as exc:
        await connection.rollback()
        raise StorageError("用户删除失败") from exc
    return expert_ids
