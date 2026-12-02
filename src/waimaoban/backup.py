"""把数据目录打成带版本说明的压缩包，并按迁移版本恢复。"""

from __future__ import annotations

import json
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from waimaoban import __version__
from waimaoban.config import Settings
from waimaoban.errors import ConfigError

_SKIP = frozenset({"venv", ".venv", "backups", "__pycache__", "node_modules"})
_SHANGHAI = ZoneInfo("Asia/Shanghai")


def latest_schema() -> str:
    folder = Path(__file__).resolve().parent / "db" / "migrations"
    names = sorted(path.stem for path in folder.glob("*.sql"))
    if not names:
        raise ConfigError("找不到数据库迁移")
    return names[-1]


def known_schemas() -> set[str]:
    folder = Path(__file__).resolve().parent / "db" / "migrations"
    return {path.stem for path in folder.glob("*.sql")}


def create_backup(settings: Settings, destination: Path | None = None) -> Path:
    root = settings.data_dir
    if not root.is_dir():
        raise ConfigError("数据目录不存在，请先运行 waimaoban init")
    stamp = datetime.now(_SHANGHAI).strftime("%Y%m%d%H%M%S")
    folder = destination if destination is not None else root / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"waimaoban-{stamp}.zip"
    manifest = {
        "app_version": __version__,
        "schema_version": latest_schema(),
    }
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if _SKIP.intersection(path.relative_to(root).parts):
                continue
            if path.resolve() == target.resolve():
                continue
            archive.write(path, path.relative_to(root).as_posix())
    return target


def restore_backup(settings: Settings, archive_path: Path) -> str:
    if not archive_path.is_file():
        raise ConfigError("找不到备份文件")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            try:
                raw = archive.read("manifest.json")
            except KeyError as exc:
                raise ConfigError("备份缺少版本说明，已拒绝恢复") from exc
            manifest = json.loads(raw.decode("utf-8"))
            schema = manifest.get("schema_version") if isinstance(manifest, dict) else None
            if not isinstance(schema, str) or schema not in known_schemas():
                raise ConfigError("备份来自不兼容的版本，已拒绝恢复")
            root = settings.data_dir
            root.mkdir(parents=True, exist_ok=True)
            for info in archive.infolist():
                if info.filename == "manifest.json":
                    continue
                relative = Path(info.filename)
                if relative.is_absolute() or ".." in relative.parts:
                    raise ConfigError("备份包含非法路径，已拒绝恢复")
                target = (root / relative).resolve()
                if target != root.resolve() and not target.is_relative_to(root.resolve()):
                    raise ConfigError("备份包含非法路径，已拒绝恢复")
                target.parent.mkdir(parents=True, exist_ok=True)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.write_bytes(archive.read(info))
    except zipfile.BadZipFile as exc:
        raise ConfigError("备份文件无法读取") from exc
    except ConfigError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ConfigError("备份文件无法读取") from exc
    return schema
