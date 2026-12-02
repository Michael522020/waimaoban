"""测试隔离：清掉外部 WAIMAOBAN_* 环境，并为每个测试建独立 MySQL 库。"""

from __future__ import annotations

import os
import uuid

import aiomysql
import pytest

# 测试用 MySQL 连接参数（凭证由运行测试时的环境变量提供）。
# 测试用 MySQL 连接参数（凭证由运行测试时的环境变量提供，模块加载时读取，
# 避免 fixture 顺序问题导致凭证被清理）。
_TEST_MYSQL_HOST = os.environ.get("WAIMAOBAN_TEST_MYSQL_HOST", "127.0.0.1")
_TEST_MYSQL_PORT = int(os.environ.get("WAIMAOBAN_TEST_MYSQL_PORT", "3306"))
_TEST_MYSQL_USER = os.environ.get("WAIMAOBAN_TEST_MYSQL_USER", "root")
_TEST_MYSQL_PASSWORD = os.environ.get("WAIMAOBAN_TEST_MYSQL_PASSWORD", "")


def _mysql_credentials() -> tuple[str, int, str, str]:
    return _TEST_MYSQL_HOST, _TEST_MYSQL_PORT, _TEST_MYSQL_USER, _TEST_MYSQL_PASSWORD


@pytest.fixture(autouse=True)
def _clear_waimaoban_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in list(os.environ):
        if key.startswith("WAIMAOBAN_"):
            monkeypatch.delenv(key, raising=False)


@pytest.fixture(autouse=True)
def _isolated_mysql_database(monkeypatch: pytest.MonkeyPatch):
    """每个测试用独立 database，结束后删除；注入 WAIMAOBAN_MYSQL_* 环境变量。"""
    import asyncio

    host, port, user, password = _mysql_credentials()
    db_name = f"waimaoban_test_{uuid.uuid4().hex[:16]}"

    async def _create() -> None:
        connection = await aiomysql.connect(
            host=host, port=port, user=user, password=password, autocommit=True
        )
        try:
            async with connection.cursor() as cursor:
                await cursor.execute(
                    f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4"
                )
        finally:
            connection.close()

    async def _drop() -> None:
        connection = await aiomysql.connect(
            host=host, port=port, user=user, password=password, autocommit=True
        )
        try:
            async with connection.cursor() as cursor:
                await cursor.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
        finally:
            connection.close()

    asyncio.run(_create())
    monkeypatch.setenv("WAIMAOBAN_MYSQL_HOST", host)
    monkeypatch.setenv("WAIMAOBAN_MYSQL_PORT", str(port))
    monkeypatch.setenv("WAIMAOBAN_MYSQL_USER", user)
    monkeypatch.setenv("WAIMAOBAN_MYSQL_PASSWORD", password)
    monkeypatch.setenv("WAIMAOBAN_MYSQL_DATABASE", db_name)
    try:
        yield db_name
    finally:
        asyncio.run(_drop())
