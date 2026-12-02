"""开机自启启动器：写入启动文件夹（不依赖 schtasks，无需管理员权限）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from waimaoban.cli import main
from waimaoban.service_win import _launcher_content, _launcher_path


def test_launcher_content_hides_window() -> None:
    content = _launcher_content()
    assert "WScript.Shell" in content
    assert "-m waimaoban run" in content
    assert ", 0, False" in content  # 0 = 隐藏窗口，False = 不等待


def test_install_writes_launcher_to_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    startup = tmp_path / "Startup"
    startup.mkdir()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    # 重定向启动目录到测试目录
    monkeypatch.setattr("waimaoban.service_win._startup_dir", lambda: startup)
    result = CliRunner().invoke(main, ["install-service"])
    assert result.exit_code == 0, result.output
    target = startup / "外贸伴自启.vbs"
    assert target.is_file()
    assert "-m waimaoban run" in target.read_text(encoding="utf-8-sig")


def test_uninstall_removes_launcher(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    startup = tmp_path / "Startup"
    startup.mkdir()
    target = startup / "外贸伴自启.vbs"
    target.write_text("stub", encoding="utf-8")
    monkeypatch.setattr("waimaoban.service_win._startup_dir", lambda: startup)
    result = CliRunner().invoke(main, ["uninstall-service"])
    assert result.exit_code == 0, result.output
    assert not target.exists()


def test_uninstall_when_missing_is_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    startup = tmp_path / "Startup"
    startup.mkdir()
    monkeypatch.setattr("waimaoban.service_win._startup_dir", lambda: startup)
    result = CliRunner().invoke(main, ["uninstall-service"])
    assert result.exit_code == 0, result.output
    assert "未注册" in result.output


def test_launcher_path_uses_appdata(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("APPDATA", str(tmp_path))
    (tmp_path / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup").mkdir(parents=True)
    path = _launcher_path()
    assert path.parent.name == "Startup"
    assert str(tmp_path) in str(path)
