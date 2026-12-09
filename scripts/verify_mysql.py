"""MySQL 迁移验证脚本（用户凭证到位后运行）。

用法：
    WAIMAOBAN_MYSQL_USER=root WAIMAOBAN_MYSQL_PASSWORD=xxx \
        .venv/Scripts/python scripts/verify_mysql.py [--keep]

做三件事：
1. 用提供的凭证连接本机 MySQL，打印版本与关键变量（ngram_token_size 等）。
2. 创建临时库 waimaoban_verify_<pid>，跑全部迁移，列出建好的表。
3. 做一次最小 CRUD + FTS 冒烟测试，验证兼容层与方言转换。
默认结束删除临时库；--keep 保留供排查。
"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


async def _connect(host: str, port: int, user: str, password: str):
    """建一条裸连接（不经过连接池），用于建库/删库等管理操作。"""
    import aiomysql

    return await aiomysql.connect(
        host=host, port=port, user=user, password=password, autocommit=True
    )


async def main() -> int:
    host = os.environ.get("WAIMAOBAN_MYSQL_HOST", "127.0.0.1")
    port = int(os.environ.get("WAIMAOBAN_MYSQL_PORT", "3306"))
    user = os.environ.get("WAIMAOBAN_MYSQL_USER", "root")
    password = os.environ.get("WAIMAOBAN_MYSQL_PASSWORD", "")
    keep = "--keep" in sys.argv
    db = f"waimaoban_verify_{os.getpid()}"

    from waimaoban.config import Settings
    from waimaoban.db import Database, migrate

    # 1) 用裸连接检查服务器信息
    print(f"[1] 连接 {user}@{host}:{port} ...")
    root = await _connect(host, port, user, password)
    try:
        async with root.cursor() as cur:
            await cur.execute("SELECT VERSION()")
            print("    MySQL 版本:", (await cur.fetchone())[0])
            await cur.execute("SHOW VARIABLES LIKE 'ngram_token_size'")
            row = await cur.fetchone()
            print("    ngram_token_size:", row[1] if row else "未启用 ngram")
            await cur.execute("SHOW VARIABLES LIKE 'innodb_ft_min_token_size'")
            row = await cur.fetchone()
            print("    innodb_ft_min_token_size:", row[1] if row else "N/A")
    finally:
        root.close()

    # 2) 建临时库并跑迁移
    print(f"[2] 创建临时库 {db} ...")
    root = await _connect(host, port, user, password)
    try:
        async with root.cursor() as cur:
            await cur.execute(f"CREATE DATABASE `{db}` CHARACTER SET utf8mb4")
    finally:
        root.close()

    settings = Settings(
        mysql_host=host,
        mysql_port=port,
        mysql_user=user,
        mysql_password=password,
        mysql_database=db,
        mysql_pool_size=3,
    )
    database = Database(settings)
    try:
        await database.connect()
        applied = await migrate(database)
        print("    已应用迁移:", ", ".join(applied))
        async with database.acquire() as connection:
            cur = await connection.execute(
                "SELECT TABLE_NAME FROM information_schema.TABLES "
                "WHERE TABLE_SCHEMA=? ORDER BY TABLE_NAME",
                (db,),
            )
            tables = [str(r[0]) for r in await cur.fetchall()]
        print(f"    建表 {len(tables)} 张:", ", ".join(tables))

        # 3) 最小冒烟：FTS 建表 + 查询
        print("[3] FTS 冒烟测试 ...")
        async with database.acquire() as connection:
            # 用 ? 占位符（业务代码的统一写法），兼容层会转成 MySQL 的 %s
            await connection.execute(
                "INSERT INTO memories_fts (id, content) VALUES (?, ?)",
                ("smoke-1", "信用证溢短装条款"),
            )
            await connection.commit()
            cur = await connection.execute(
                "SELECT id FROM memories_fts WHERE MATCH(content) AGAINST (? IN BOOLEAN MODE)",
                ("信用证",),
            )
            hit = await cur.fetchone()
            print("    FTS 命中:", (hit[0],) if hit else "无（需核对 ngram_token_size 与查询词）")
    finally:
        await database.close()
        if not keep:
            root = await _connect(host, port, user, password)
            try:
                async with root.cursor() as cur:
                    await cur.execute(f"DROP DATABASE `{db}`")
                print(f"[4] 已删除临时库 {db}")
            finally:
                root.close()
        else:
            print(f"[4] --keep：保留临时库 {db}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
