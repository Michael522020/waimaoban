"""Windows 开机自启：写入当前用户的「启动」文件夹（无需管理员权限）。

比计划任务稳妥：schtasks /Create 在很多受管环境里会被安全策略拒绝，
而「启动」文件夹是用户目录，当前用户永远有写权限，登录时自动执行。
启动器用 VBScript 包装，避免每次登录弹出黑色命令行窗口。
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import click

_STARTUP_FILE = "外贸伴自启.vbs"


def _startup_dir() -> Path:
    """当前用户的启动文件夹：%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Startup。"""
    appdata = os.environ.get("APPDATA", "").strip()
    if not appdata:
        raise click.ClickException("未找到 APPDATA，本命令仅在 Windows 桌面环境可用")
    path = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
    if not path.is_dir():
        raise click.ClickException(f"启动文件夹不存在：{path}")
    return path


def _launcher_path() -> Path:
    return _startup_dir() / _STARTUP_FILE


def _launcher_content() -> str:
    """VBScript 启动器：隐藏窗口运行，False 表示不等待进程结束。"""
    python = Path(sys.executable).resolve()
    command = f'"{python}" -m waimaoban run'
    # 双引号在 VBScript 字符串里用两对双引号转义
    quoted = command.replace('"', '""')
    return (
        "' 外贸伴开机自启（由 waimaoban install-service 生成）\n"
        "Set WshShell = CreateObject(\"WScript.Shell\")\n"
        f'WshShell.Run "{quoted}", 0, False\n'
    )


def install_service() -> None:
    """注册开机自启：把隐藏窗口的启动器写入当前用户的启动文件夹。"""
    target = _launcher_path()
    target.write_text(_launcher_content(), encoding="utf-8-sig")
    click.echo(f"已注册开机自启：{target}")
    click.echo("下次登录 Windows 时自动启动外贸伴（无黑窗）。")
    click.echo("立即启动：python -m waimaoban run")
    click.echo("卸载自启：waimaoban uninstall-service")


def uninstall_service() -> None:
    """移除开机自启启动器。"""
    target = _launcher_path()
    if not target.is_file():
        click.echo("开机自启未注册，无需卸载。")
        return
    target.unlink()
    click.echo(f"已移除开机自启：{target}")
