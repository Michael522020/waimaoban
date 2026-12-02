"""配置目录与环境变量覆盖。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from waimaoban.config import ensure_dirs, load_settings


def test_ensure_dirs_and_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("WAIMAOBAN_PORT", "9099")
    monkeypatch.setenv("WAIMAOBAN_LOG_LEVEL", "debug")

    settings = load_settings()
    assert settings.data_dir == tmp_path
    assert settings.port == 9099
    assert settings.log_level == "debug"

    ensure_dirs(settings)
    assert (tmp_path / "secrets").is_dir()
    assert (tmp_path / "agents").is_dir()
    assert (tmp_path / "logs").is_dir()
    assert not (tmp_path / "waimaoban.db").exists()

    written = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert written == {
        "host": "127.0.0.1",
        "port": 9099,
        "log_level": "debug",
        "redact_pii": True,
        "mysql_host": "127.0.0.1",
        "mysql_port": 3306,
        "mysql_user": "root",
        "mysql_database": written["mysql_database"],  # 由测试隔离 fixture 注入
        "mysql_pool_size": 5,
    }

    (tmp_path / "config.json").write_text(
        json.dumps({"host": "127.0.0.1", "port": 7777, "log_level": "warning"}) + "\n",
        encoding="utf-8",
    )
    ensure_dirs(load_settings())
    kept = json.loads((tmp_path / "config.json").read_text(encoding="utf-8"))
    assert kept["port"] == 7777
    assert kept["log_level"] == "warning"


def test_env_overrides_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    (tmp_path / "config.json").write_text(
        json.dumps({"host": "0.0.0.0", "port": 7777, "log_level": "error"}) + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("WAIMAOBAN_PORT", "9099")

    settings = load_settings()
    assert settings.port == 9099
    assert settings.host == "0.0.0.0"
    assert settings.log_level == "error"


def test_config_file_used_when_env_absent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("WAIMAOBAN_DATA_DIR", str(tmp_path))
    (tmp_path / "config.json").write_text(
        json.dumps({"port": 7777, "log_level": "warning"}) + "\n",
        encoding="utf-8",
    )
    settings = load_settings()
    assert settings.port == 7777
    assert settings.log_level == "warning"
    assert settings.host == "127.0.0.1"
