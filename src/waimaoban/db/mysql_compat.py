"""aiomysql 兼容层：提供 aiosqlite 风格的 API，让业务仓储 SQL 尽量不改。

设计要点（v3.0 全量替换 SQLite）：
- ``execute(sql, params)`` / ``executemany`` / ``fetchone`` / ``fetchall`` / ``commit``
- ``?`` 占位符自动转 MySQL 的 ``%s``（只替换字符串字面量之外的问号）
- SQL 文本里的字面 ``%`` 自动转义为 ``%%``（pymysql 参数化查询要求）
- ``INSERT OR IGNORE`` → ``INSERT IGNORE``
- 行对象支持 ``row["列名"]`` 与 ``row[0]``，兼容 aiosqlite.Row 的使用方式
- pymysql 异常映射回 sqlite3 异常，业务层 ``except sqlite3.IntegrityError`` 等继续生效
- ``executescript`` 拆分为单条语句顺序执行（aiomysql 不支持多语句一次执行）
- ``lastrowid`` 与 ``rowcount`` 透传
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from typing import Any

from aiomysql import Connection as AiMysqlConnection
from aiomysql import Cursor as AiMysqlCursor
from pymysql.err import IntegrityError as PyIntegrityError
from pymysql.err import OperationalError as PyOperationalError
from pymysql.err import ProgrammingError as PyProgrammingError

# aiomysql 0.3.2 与 pymysql >= 1.1 不兼容：aiomysql 的 bytes 参数转义
# 引用的 escape_bytes_prefixed 在 pymysql 里已变成占位字符串
# （'DO NOT IMPORT THIS!!!'），导致 BLOB 参数（如知识库向量）写入时抛
# TypeError。这里注入 pymysql 提供的真实实现。
try:  # pragma: no cover - 仅在不兼容组合下生效
    import aiomysql.connection as _aiomysql_connection
    from pymysql.converters import escape_bytes as _escape_bytes

    if not callable(_aiomysql_connection.escape_bytes_prefixed):
        _aiomysql_connection.escape_bytes_prefixed = _escape_bytes
except (ImportError, AttributeError):
    pass


class Row:
    """兼容 aiosqlite.Row 的行：支持列名索引与位置索引。"""

    __slots__ = ("_columns", "_values")

    def __init__(self, columns: Sequence[str], values: Sequence[Any]) -> None:
        self._columns = tuple(columns)
        self._values = tuple(values)

    def __getitem__(self, key: str | int) -> Any:
        if isinstance(key, int):
            return self._values[key]
        try:
            return self._values[self._columns.index(key)]
        except ValueError as exc:
            raise KeyError(key) from exc

    def keys(self) -> tuple[str, ...]:
        return self._columns

    def __len__(self) -> int:
        return len(self._values)

    def __iter__(self) -> Iterator[Any]:
        return iter(self._values)

    def __repr__(self) -> str:
        return f"Row({dict(zip(self._columns, self._values, strict=False))})"


def _translate_sql(sql: str, *, escape_percent: bool) -> str:
    """把 SQLite SQL 转成 MySQL：占位符、INSERT OR IGNORE、字面 % 转义。

    ``escape_percent`` 为 True 时（带参数执行），SQL 文本里的字面 ``%`` 需写成
    ``%%``，否则 pymysql 会把它当格式化符；由 ``?`` 生成的 ``%s`` 不受影响。
    """
    result = re.sub(
        r"INSERT\s+OR\s+IGNORE", "INSERT IGNORE", sql, flags=re.IGNORECASE
    )
    # SQLite 的 BEGIN IMMEDIATE 在 MySQL 里写作 START TRANSACTION。
    result = re.sub(
        r"BEGIN\s+IMMEDIATE", "START TRANSACTION", result, flags=re.IGNORECASE
    )
    # 只替换字符串字面量之外的 '?'；字面 % 的转义与是否处于引号内无关。
    out: list[str] = []
    in_quote: str | None = None
    index = 0
    while index < len(result):
        char = result[index]
        if in_quote:
            out.append(char)
            if char == in_quote:
                # 处理 SQL 转义的双写引号（'' 或 ``）
                if index + 1 < len(result) and result[index + 1] == in_quote:
                    out.append(result[index + 1])
                    index += 2
                    continue
                in_quote = None
        else:
            if char in ("'", "`", '"'):
                in_quote = char
                out.append(char)
            elif char == "?":
                out.append("%s")
            elif char == "%" and escape_percent:
                out.append("%%")
            else:
                out.append(char)
        index += 1
    return "".join(out)


def _split_statements(script: str) -> list[str]:
    """把迁移脚本按分号拆成单条语句，忽略行注释与字符串内的分号。"""
    statements: list[str] = []
    buffer: list[str] = []
    in_quote: str | None = None
    line_comment = False
    block_comment = False
    index = 0
    while index < len(script):
        char = script[index]
        nxt = script[index + 1] if index + 1 < len(script) else ""

        if line_comment:
            if char == "\n":
                line_comment = False
                buffer.append("\n")
            index += 1
            continue
        if block_comment:
            if char == "*" and nxt == "/":
                block_comment = False
                index += 2
                continue
            index += 1
            continue
        if in_quote:
            buffer.append(char)
            if char == in_quote:
                if nxt == in_quote:
                    buffer.append(nxt)
                    index += 2
                    continue
                in_quote = None
            index += 1
            continue

        if char == "-" and nxt == "-":
            line_comment = True
            index += 2
            continue
        if char == "/" and nxt == "*":
            block_comment = True
            index += 2
            continue
        if char in ("'", "`", '"'):
            in_quote = char
            buffer.append(char)
        elif char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
        else:
            buffer.append(char)
        index += 1

    tail = "".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def _params(params: Any) -> tuple[Any, ...] | None:
    if params is None:
        return None
    if isinstance(params, (tuple, list)):
        return tuple(params)
    return (params,)


def _reraise(exc: Exception) -> None:
    """把 pymysql 异常映射回 sqlite3 异常，业务层无需改动异常捕获。"""
    if isinstance(exc, PyIntegrityError):
        raise sqlite3.IntegrityError(str(exc)) from exc
    if isinstance(exc, (PyOperationalError, PyProgrammingError)):
        raise sqlite3.OperationalError(str(exc)) from exc
    raise exc


class Cursor:
    """包装 aiomysql Cursor，兼容 aiosqlite Cursor 的读取方式。"""

    def __init__(self, cursor: AiMysqlCursor) -> None:
        self._cursor = cursor

    @property
    def rowcount(self) -> int:
        return int(self._cursor.rowcount or 0)

    @property
    def lastrowid(self) -> int | None:
        value = self._cursor.lastrowid
        return int(value) if value else None

    @property
    def description(self) -> Any:
        return self._cursor.description

    async def fetchone(self) -> Row | None:
        raw = await self._cursor.fetchone()
        if raw is None:
            return None
        return _to_row(self._cursor.description, raw)

    async def fetchall(self) -> list[Row]:
        raws = await self._cursor.fetchall()
        return [_to_row(self._cursor.description, raw) for raw in raws]

    async def close(self) -> None:
        await self._cursor.close()


def _to_row(description: Any, values: Sequence[Any]) -> Row:
    columns = [str(item[0]) for item in (description or ())]
    return Row(columns, values)


class Connection:
    """包装 aiomysql Connection，提供 aiosqlite 风格接口。"""

    def __init__(self, connection: AiMysqlConnection) -> None:
        self._connection = connection

    async def execute(self, sql: str, params: Any = None) -> Cursor:
        values = _params(params)
        cursor = await self._connection.cursor()
        try:
            await cursor.execute(_translate_sql(sql, escape_percent=values is not None), values)
            return Cursor(cursor)
        except Exception as exc:
            await cursor.close()
            _reraise(exc)
            raise  # pragma: no cover - _reraise 总是抛出

    async def executemany(self, sql: str, params: Iterable[Any]) -> Cursor:
        values = [_params(item) for item in params]
        cursor = await self._connection.cursor()
        try:
            await cursor.executemany(
                _translate_sql(sql, escape_percent=True), values
            )
            return Cursor(cursor)
        except Exception as exc:
            await cursor.close()
            _reraise(exc)
            raise  # pragma: no cover - _reraise 总是抛出

    async def executescript(self, script: str) -> None:
        """逐条执行迁移脚本（aiomysql 不支持一次执行多语句）。"""
        for statement in _split_statements(script):
            await self.execute(statement)

    async def commit(self) -> None:
        await self._connection.commit()

    async def rollback(self) -> None:
        await self._connection.rollback()

    def close(self) -> None:
        # aiomysql.Connection.close() 是同步方法（关闭 transport），返回 None。
        self._connection.close()

    @property
    def closed(self) -> bool:
        """底层连接是否已断开（取消中断、服务端断连等）。

        aiomysql 在读包期间收到 CancelledError 会直接关掉 transport，
        连接池靠这个属性识别坏连接并重建。
        """
        return bool(self._connection.closed)

    def __repr__(self) -> str:
        return f"<MySQL Connection {self._connection!r}>"
