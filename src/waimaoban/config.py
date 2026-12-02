"""进程配置与 ~/.waimaoban 目录布局。"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic.fields import FieldInfo
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from waimaoban.errors import ConfigError

logger = logging.getLogger(__name__)

_LOG_LEVELS = frozenset({"debug", "info", "warning", "error", "critical"})


def default_data_dir() -> Path:
    return Path.home() / ".waimaoban"


def _data_dir_from_env() -> Path:
    raw = os.environ.get("WAIMAOBAN_DATA_DIR", "").strip()
    if not raw:
        return default_data_dir()
    return Path(raw).expanduser()


def _read_config_file() -> dict[str, Any]:
    path = _data_dir_from_env() / "config.json"
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError(f"配置文件无法读取：{path}") from exc
    if not isinstance(loaded, dict):
        raise ConfigError(f"配置文件格式无效：{path}")
    return loaded


class _ConfigJsonSource(PydanticBaseSettingsSource):
    """读取数据目录中的 config.json。优先级低于环境变量。"""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        data = _read_config_file()
        if field_name in data and field_name != "data_dir":
            return data[field_name], field_name, False
        return None, field_name, False

    def __call__(self) -> dict[str, Any]:
        data = _read_config_file()
        allowed = self.settings_cls.model_fields
        return {
            key: value
            for key, value in data.items()
            if key in allowed and key != "data_dir"
        }


class Settings(BaseSettings):
    """环境变量前缀 WAIMAOBAN_。data_dir 只来自环境变量或默认家目录。"""

    model_config = SettingsConfigDict(
        env_prefix="WAIMAOBAN_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
    )

    data_dir: Path = Field(default_factory=default_data_dir)
    host: str = "127.0.0.1"
    port: int = Field(default=8088, ge=1, le=65535)
    log_level: str = "info"
    redact_pii: bool = True
    predict_threshold: int = Field(default=70, ge=0, le=100)

    # MySQL 连接配置（v3.0 起完全替换 SQLite）
    mysql_host: str = "127.0.0.1"
    mysql_port: int = Field(default=3306, ge=1, le=65535)
    mysql_user: str = "waimaoban"
    mysql_password: str = ""
    mysql_database: str = "waimaoban"
    mysql_pool_size: int = Field(default=5, ge=1, le=50)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (
            init_settings,
            env_settings,
            dotenv_settings,
            _ConfigJsonSource(settings_cls),
            file_secret_settings,
        )

    @field_validator("data_dir", mode="before")
    @classmethod
    def _expand_data_dir(cls, value: object) -> Path:
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError("数据目录不能为空")
        return Path(str(value)).expanduser()

    @field_validator("host")
    @classmethod
    def _host_not_empty(cls, value: str) -> str:
        host = value.strip()
        if not host:
            raise ValueError("监听地址不能为空")
        return host

    @field_validator("log_level")
    @classmethod
    def _normalize_log_level(cls, value: str) -> str:
        level = value.strip().lower()
        if level not in _LOG_LEVELS:
            raise ValueError("日志级别无效，可选 debug、info、warning、error、critical")
        return level

    @property
    def db_path(self) -> Path:
        return self.data_dir / "waimaoban.db"

    @property
    def secrets_dir(self) -> Path:
        return self.data_dir / "secrets"

    @property
    def agents_dir(self) -> Path:
        return self.data_dir / "agents"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def config_path(self) -> Path:
        return self.data_dir / "config.json"

    def config_payload(self) -> dict[str, object]:
        return {
            "host": self.host,
            "port": self.port,
            "log_level": self.log_level,
            "redact_pii": self.redact_pii,
            "mysql_host": self.mysql_host,
            "mysql_port": self.mysql_port,
            "mysql_user": self.mysql_user,
            "mysql_database": self.mysql_database,
            "mysql_pool_size": self.mysql_pool_size,
        }


def load_settings() -> Settings:
    return Settings()


def write_secret(settings: Settings, relative_name: str, content: str) -> str:
    """把密钥写入 secrets/，权限收紧为仅当前用户可读。返回相对路径。"""
    path = _secret_path(settings, relative_name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    _restrict_private(path)
    return relative_name.replace("\\", "/")


def read_secret(settings: Settings, relative_name: str) -> str:
    path = _secret_path(settings, relative_name)
    if not path.is_file():
        raise ConfigError("模型密钥文件不存在，请重新登记模型")
    return path.read_text(encoding="utf-8")


def delete_secret(settings: Settings, relative_name: str) -> None:
    path = _secret_path(settings, relative_name)
    if path.is_file():
        path.unlink()


def _secret_path(settings: Settings, relative_name: str) -> Path:
    if not relative_name or Path(relative_name).is_absolute():
        raise ConfigError("密钥路径无效")
    parts = Path(relative_name).parts
    if ".." in parts:
        raise ConfigError("密钥路径无效")
    return settings.secrets_dir.joinpath(*parts)


def ensure_dirs(settings: Settings) -> None:
    """创建 FR-01 目录。config.json 不存在时写入当前生效配置，已存在则不覆盖。"""
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.agents_dir.mkdir(parents=True, exist_ok=True)
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    settings.secrets_dir.mkdir(parents=True, exist_ok=True)
    _restrict_private(settings.secrets_dir)
    if settings.config_path.exists():
        return
    text = json.dumps(settings.config_payload(), ensure_ascii=False, indent=2) + "\n"
    settings.config_path.write_text(text, encoding="utf-8")
    _restrict_private(settings.config_path)


def _restrict_private(path: Path) -> None:
    """密钥与配置仅当前用户可访问。失败则中止，不放行。"""
    try:
        if os.name == "nt":
            _restrict_windows(path)
        else:
            os.chmod(path, 0o700 if path.is_dir() else 0o600)
    except OSError as exc:
        logger.error("收紧权限失败：%s", path, exc_info=exc)
        raise ConfigError(f"无法收紧目录权限：{path}") from exc


def _restrict_windows(path: Path) -> None:
    user = _windows_user()
    grant = f"{user}:(OI)(CI)F" if path.is_dir() else f"{user}:F"
    _run_icacls(["icacls", str(path), "/grant:r", grant])
    _run_icacls(["icacls", str(path), "/inheritance:r"])


def _windows_user() -> str:
    completed = subprocess.run(
        ["whoami"],
        check=False,
        capture_output=True,
    )
    if completed.returncode != 0:
        raise OSError("无法确定当前 Windows 用户")
    user = completed.stdout.decode("utf-8", errors="replace").strip()
    if not user:
        user = completed.stdout.decode("mbcs", errors="replace").strip()
    if not user:
        raise OSError("无法确定当前 Windows 用户")
    return user


def _run_icacls(args: list[str]) -> None:
    completed = subprocess.run(args, check=False, capture_output=True)
    if completed.returncode != 0:
        detail = completed.stderr.decode("mbcs", errors="replace").strip()
        logger.error("icacls 失败：%s", detail)
        raise OSError(detail or "icacls 执行失败")
