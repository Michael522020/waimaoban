"""数据库层对外协议（Protocol）：业务仓储只依赖这里，不绑定具体驱动。

原来业务代码把连接标注成 ``aiosqlite.Connection``。v3.0 换成 MySQL 后运行时
走的是 ``db/mysql_compat.py`` 的包装对象，标注和实际类型对不上，``mypy --strict``
会报一百多个 arg-type 错误。这里用结构化类型把「业务层到底需要连接提供什么」
显式写出来：

- 业务仓储签名写 ``Connection`` / ``Row``，不再提 aiosqlite；
- 具体实现（``mysql_compat.Connection`` / ``Cursor`` / ``Row``）不需要继承，
  mypy 按结构自动判定是否满足；
- 以后换驱动（例如再换回别的库）只要满足这套协议，业务层零改动。

「最小面」原则：协议只声明业务层真正调用到的成员，多一个都不加。
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Sequence
from typing import Any, Protocol


class Row(Protocol):
    """一行查询结果，支持列名与位置两种取值方式。

    ``fetchone()`` / ``fetchall()`` 返回的行对象都满足本协议，
    典型用法：``row["id"]``、``row[0]``、``dict(row)``。
    """

    def __getitem__(self, key: str | int) -> Any: ...

    def keys(self) -> Sequence[str]: ...

    def __len__(self) -> int: ...

    def __iter__(self) -> Iterator[Any]: ...


class Cursor(Protocol):
    """执行结果游标。"""

    @property
    def rowcount(self) -> int: ...

    @property
    def lastrowid(self) -> int | None: ...

    @property
    def description(self) -> Any: ...

    async def fetchone(self) -> Row | None: ...

    async def fetchall(self) -> Sequence[Row]: ...

    async def close(self) -> None: ...


class Connection(Protocol):
    """一条数据库连接（业务层可见的部分）。

    注意 ``close()`` 是同步方法：aiomysql 的关闭只释放 transport，不需要 await。
    """

    async def execute(self, sql: str, params: Any = None) -> Cursor: ...

    async def executemany(self, sql: str, params: Iterable[Any]) -> Cursor: ...

    async def executescript(self, script: str) -> None: ...

    async def commit(self) -> None: ...

    async def rollback(self) -> None: ...

    def close(self) -> None: ...


__all__ = ["Connection", "Cursor", "Row"]
