"""命令行：waimaoban init / waimaoban run。"""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import sys
from pathlib import Path
from typing import IO, Any

import click
import uvicorn
from pydantic import ValidationError

from waimaoban.backup import create_backup, restore_backup
from waimaoban.config import Settings, ensure_dirs, load_settings
from waimaoban.db import Database, admin_exists, create_admin, migrate
from waimaoban.errors import ConfigError, LebanError
from waimaoban.passwords import validate_password, validate_username

logger = logging.getLogger(__name__)


class CommandError(click.ClickException):
    """命令行错误。只输出简体中文，不附加英文前缀。"""

    def show(self, file: IO[Any] | None = None) -> None:
        click.echo(self.format_message(), file=file, err=True)


@click.group()
def main() -> None:
    """外贸伴本地私有助手。"""


@main.command("init")
@click.option("--username", default=None, help="管理员用户名；省略则交互输入")
@click.option(
    "--password",
    default=None,
    help="管理员密码，仅供脚本使用；交互运行请省略，以免进入命令历史",
)
def init_cmd(username: str | None, password: str | None) -> None:
    """创建数据目录、初始化数据库，并建立管理员账号。"""
    settings = _settings()
    _configure_logging(settings.log_level)
    try:
        if username is not None:
            username = validate_username(username)
        if password is not None:
            validate_password(password)
    except ValueError as exc:
        raise CommandError(str(exc)) from exc
    try:
        ensure_dirs(settings)
        has_admin, applied = asyncio.run(_prepare(settings))
    except LebanError as exc:
        raise CommandError(exc.message) from exc
    for version in applied:
        click.echo(f"已应用数据库迁移：{version}")
    if has_admin:
        click.echo("管理员已存在，跳过创建。")
        _finish(settings)
        return
    try:
        name, secret = _credentials(username, password)
        asyncio.run(_create_admin(settings, name, secret))
    except LebanError as exc:
        raise CommandError(exc.message) from exc
    except ValueError as exc:
        raise CommandError(str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise CommandError("用户名已存在") from exc
    click.echo(f"已创建管理员：{name}")
    _finish(settings)


@main.command("run")
def run_cmd() -> None:
    """启动服务。"""
    settings = _settings()
    uvicorn.run(
        "waimaoban.server:app",
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level,
    )


@main.command("backup")
@click.option("--output", default=None, type=click.Path(path_type=Path), help="备份目录")
def backup_cmd(output: Path | None) -> None:
    """把数据目录打包成带时间戳的压缩文件，不包含虚拟环境。"""
    settings = _settings()
    try:
        path = create_backup(settings, output)
    except LebanError as exc:
        raise CommandError(exc.message) from exc
    click.echo(f"已生成备份：{path}")


@main.command("restore")
@click.argument("archive", type=click.Path(path_type=Path, exists=True))
def restore_cmd(archive: Path) -> None:
    """从备份恢复数据目录，并继续执行数据库迁移。"""
    settings = _settings()
    try:
        schema = restore_backup(settings, archive)
        applied = asyncio.run(_prepare(settings))[1]
    except LebanError as exc:
        raise CommandError(exc.message) from exc
    click.echo(f"已恢复备份，版本 {schema}")
    for version in applied:
        click.echo(f"已应用数据库迁移：{version}")


@main.command("install-service")
def install_service_cmd() -> None:
    """注册开机自启（Windows 计划任务，当前用户登录时启动）。"""
    from waimaoban.service_win import install_service

    install_service()


@main.command("uninstall-service")
def uninstall_service_cmd() -> None:
    """移除开机自启计划任务。"""
    from waimaoban.service_win import uninstall_service

    uninstall_service()


def _settings() -> Settings:
    try:
        return load_settings()
    except ValidationError as exc:
        logger.warning("配置校验失败：%s", exc)
        raise CommandError("配置无效，请检查环境变量 WAIMAOBAN_* 与 config.json") from exc
    except ConfigError as exc:
        raise CommandError(exc.message) from exc


def _configure_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


def _finish(settings: Settings) -> None:
    click.echo(f"初始化完成。数据目录：{settings.data_dir}")
    click.echo("接下来可以运行 waimaoban run 启动服务。")


def _credentials(username: str | None, password: str | None) -> tuple[str, str]:
    if username is None:
        username = _prompt_line("请输入管理员用户名", hidden=False)
    name = validate_username(username)
    if password is None:
        secret = _prompt_password()
    else:
        validate_password(password)
        secret = password
    return name, secret


def _prompt_password() -> str:
    while True:
        password = _prompt_line("请输入管理员密码", hidden=True)
        confirm = _prompt_line("请再次输入管理员密码", hidden=True)
        if password != confirm:
            click.echo("两次输入的密码不一致，请重试。", err=True)
            continue
        try:
            validate_password(password)
        except ValueError as exc:
            click.echo(str(exc), err=True)
            continue
        return password


def _prompt_line(label: str, *, hidden: bool) -> str:
    """终端中隐藏密码。管道输入改读标准输入，避免 Windows 控制台读键一直等待。"""
    if sys.stdin.isatty():
        return str(click.prompt(label, hide_input=hidden))
    click.echo(f"{label}：", nl=False)
    line = sys.stdin.readline()
    if line == "":
        raise CommandError("未读到输入，请在终端中运行，或使用 --username 与 --password")
    click.echo()
    return line.rstrip("\r\n")


async def _prepare(settings: Settings) -> tuple[bool, list[str]]:
    database = Database(settings)
    await database.connect()
    try:
        applied = await migrate(database)
        async with database.acquire() as connection:
            exists = await admin_exists(connection)
        return exists, applied
    finally:
        await database.close()


async def _create_admin(settings: Settings, username: str, password: str) -> None:
    database = Database(settings)
    await database.connect()
    try:
        async with database.acquire() as connection:
            await create_admin(connection, username, password)
    finally:
        await database.close()
