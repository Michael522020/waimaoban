"""init 建库后，run 的健康检查返回 200。"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

from waimaoban.cli import main
from waimaoban.db import Database
from waimaoban.passwords import verify_password

ROOT = Path(__file__).resolve().parents[2]
_TABLES = {
    "users",
    "experts",
    "models",
    "sessions",
    "messages",
    "memories",
    "memories_fts",
    "skills",
    "knowledge_bases",
    "kb_docs",
    "kb_chunks",
    "channels",
    "cron_jobs",
    "notifications",
    "radar_cards",
    "radar_signals",
    "radar_reports_fts",
    "media_assets",
    "video_usage",
    "approvals",
    "mcp_servers",
    "mcp_bindings",
    "audit_log",
    "schema_migrations",
}


def _output(result: object) -> str:
    output = getattr(result, "output", "") or ""
    stderr = getattr(result, "stderr", "") or ""
    return f"{output}{stderr}"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_init_prompts_for_admin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(
        main,
        ["init"],
        input="admin\nAdmin1234\nAdmin1234\n",
    )
    assert result.exit_code == 0, _output(result)
    assert "已创建管理员：admin" in _output(result)
    assert "Admin1234" not in _output(result)


def test_init_rejects_weak_password(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    result = CliRunner().invoke(main, ["init", "--username", "admin", "--password", "short"])
    assert result.exit_code != 0
    assert "密码至少 8 位" in _output(result)
    # 密码校验在任何建库动作之前中止，数据目录不应被创建。
    assert not tmp_path.exists() or not any(tmp_path.iterdir())


@pytest.mark.slow
def test_init_then_health(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(data_dir))
    runner = CliRunner()

    created = runner.invoke(
        main, ["init", "--username", "admin", "--password", "Admin1234"]
    )
    assert created.exit_code == 0, _output(created)
    assert "已创建管理员：admin" in _output(created)
    assert "Admin1234" not in _output(created)
    # MySQL 下数据存于服务端 database，本地 data_dir 只放密钥/工作区/日志。
    assert (data_dir / "secrets").is_dir()
    assert (data_dir / "agents").is_dir()
    assert (data_dir / "logs").is_dir()

    again = runner.invoke(main, ["init", "--username", "other", "--password", "Admin1234"])
    assert again.exit_code == 0, _output(again)
    assert "管理员已存在" in _output(again)

    import asyncio

    from waimaoban.config import load_settings

    async def _inspect() -> None:
        settings = load_settings()
        database = Database(settings)
        await database.connect()
        try:
            async with database.acquire() as connection:
                cur = await connection.execute(
                    "SELECT TABLE_NAME FROM information_schema.TABLES "
                    "WHERE TABLE_SCHEMA = ?",
                    (settings.mysql_database,),
                )
                names = {str(row[0]) for row in await cur.fetchall()}
                assert names >= _TABLES
                cur = await connection.execute(
                    "SELECT username, password_hash, role FROM users"
                )
                row = await cur.fetchone()
                assert row is not None
                assert row[0] == "admin"
                assert row[2] == "admin"
                assert "Admin1234" not in str(row[1])
                assert verify_password("Admin1234", str(row[1]))
                cur = await connection.execute("SELECT version FROM schema_migrations")
                versions = await cur.fetchall()
                assert {row[0] for row in versions} == {
                    "001_init",
                    "002_owner_scope",
                    "003_approval_detail",
                    "004_knowledge_base",
                    "005_mcp",
                    "006_cron_notify",
                    "007_channels_meta",
                    "008_kuajing",
                    "009_inquiries",
                    "010_profiles",
                    "011_trade_flow",
                    "012_kuajing_flow",
                }
        finally:
            await database.close()

    asyncio.run(_inspect())
    _assert_memory_search()

    port = _free_port()
    env = os.environ.copy()
    env["WAIMAOBAN_DATA_DIR"] = str(data_dir)
    env["WAIMAOBAN_HOST"] = "127.0.0.1"
    env["WAIMAOBAN_PORT"] = str(port)
    env["PYTHONUTF8"] = "1"
    env["PYTHONPATH"] = str(ROOT / "src")
    log_path = tmp_path / "server.log"
    log_file = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, "-m", "waimaoban", "run"],
        cwd=ROOT,
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        body = _wait_health(port, process, log_path)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        log_file.close()
    assert body == {"status": "ok", "version": "0.3.0"}


def _wait_health(port: int, process: subprocess.Popen[bytes], log_path: Path) -> dict[str, object]:
    url = f"http://127.0.0.1:{port}/api/health"
    deadline = time.time() + 20
    last_error = "服务未在时限内就绪"
    while time.time() < deadline:
        if process.poll() is not None:
            break
        try:
            with urllib.request.urlopen(url, timeout=1) as response:
                assert response.status == 200
                loaded = json.loads(response.read().decode("utf-8"))
                if not isinstance(loaded, dict):
                    raise AssertionError("健康检查响应不是 JSON 对象")
                return loaded
        except (urllib.error.URLError, TimeoutError, AssertionError) as exc:
            last_error = str(exc)
            time.sleep(0.1)
    log_text = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    raise AssertionError(f"{last_error}\n{log_text}")


def _assert_memory_search() -> None:
    import asyncio
    import uuid

    from waimaoban.config import load_settings

    async def _run() -> None:
        database = Database(load_settings())
        await database.connect()
        try:
            async with database.acquire() as connection:
                user = await connection.execute(
                    "SELECT id FROM users WHERE username = ?",
                    ("admin",),
                )
                user_row = await user.fetchone()
                assert user_row is not None
                now = datetime.now(UTC).isoformat()
                expert_id = str(uuid.uuid4())
                await connection.execute(
                    """
                    INSERT INTO experts (
                        id, owner_id, name, soul_md, persona, model_id,
                        workspace_path, shared, status, created_at, updated_at
                    ) VALUES (?, ?, ?, '', '', NULL, ?, 0, 'active', ?, ?)
                    """,
                    (expert_id, user_row[0], "测试专家", f"agents/{expert_id}", now, now),
                )
                await connection.execute(
                    """
                    INSERT INTO memories (id, expert_id, content, kind, created_at)
                    VALUES (?, ?, ?, 'long_term', ?)
                    """,
                    (str(uuid.uuid4()), expert_id, "信用证溢短装条款", now),
                )
                await connection.commit()
                found = await connection.execute(
                    "SELECT id FROM memories WHERE "
                    "MATCH(content) AGAINST (? IN BOOLEAN MODE)",
                    ("溢短装",),
                )
                assert await found.fetchone() is not None
        finally:
            await database.close()

    asyncio.run(_run())
