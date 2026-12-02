"""工作台注册表：加载内置清单并对外提供查询。

设计约束〔技术方案 §22.6〕：
- 只读加载 ``profiles/*/profile.json``，不做热重载；
- 清单缺字段或 ID 重复 → 该工作台视为未安装并写审计，**不得导致启动失败**；
- 本模块**不持有业务逻辑**——导航过滤、人设预选由 API 层与前端各自消费同一份清单。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from waimaoban.profiles.models import ProfileCapability, ProfileManifest, ProfileRegistry

logger = logging.getLogger(__name__)

#: 内置清单所在目录。
BUILTIN_DIR = Path(__file__).parent / "builtin"


def load_builtin_registry() -> ProfileRegistry:
    """加载内置工作台清单。"""
    registry = ProfileRegistry()
    if not BUILTIN_DIR.is_dir():
        logger.warning("未找到内置工作台目录：%s", BUILTIN_DIR)
        return registry
    for path in sorted(BUILTIN_DIR.glob("*/profile.json")):
        manifest = _read_manifest(path)
        if manifest is None:
            continue
        if manifest.id in registry.profiles:
            logger.warning("工作台 ID 重复，已忽略后一个：%s", manifest.id)
            continue
        registry.profiles[manifest.id] = manifest
    return registry


def load_registry(root: Path | None = None) -> ProfileRegistry:
    """加载工作台清单：先内置，再叠加用户目录下的行业包。

    用户目录 ``<数据目录>/profiles/<id>/profile.json`` 可覆盖同名内置清单。
    """
    registry = load_builtin_registry()
    if root is None:
        return registry
    if not root.is_dir():
        return registry
    for path in sorted(root.glob("*/profile.json")):
        manifest = _read_manifest(path)
        if manifest is None:
            continue
        if manifest.id in registry.profiles:
            logger.info("用户行业包覆盖内置工作台：%s", manifest.id)
        registry.profiles[manifest.id] = manifest
    return registry


def _read_manifest(path: Path) -> ProfileManifest | None:
    """读取单个清单文件；任何问题都降级为"未安装"，不抛异常。"""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("工作台清单读取失败（已忽略）：%s（%s）", path, exc)
        return None
    if not isinstance(raw, dict):
        logger.warning("工作台清单格式非法（已忽略）：%s", path)
        return None
    try:
        return _parse_manifest(raw)
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("工作台清单字段缺失（已忽略）：%s（%s）", path, exc)
        return None


def _parse_manifest(raw: dict[str, Any]) -> ProfileManifest:
    """把字典转成清单对象，缺字段即抛错由上层降级。"""
    capabilities = tuple(
        ProfileCapability(key=str(item["key"]), label=str(item["label"]))
        for item in raw.get("capabilities", [])
        if isinstance(item, dict) and item.get("key") and item.get("label")
    )
    return ProfileManifest(
        id=str(raw["id"]),
        name=str(raw["name"]),
        description=str(raw.get("description", "")),
        icon=str(raw.get("icon", "app")),
        color=str(raw.get("color", "#1f6feb")),
        capabilities=capabilities,
        default_personas=tuple(str(item) for item in raw.get("default_personas", [])),
        default_skill_packages=tuple(str(item) for item in raw.get("default_skill_packages", [])),
        knowledge_templates=tuple(str(item) for item in raw.get("knowledge_templates", [])),
    )
