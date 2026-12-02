"""工作台（行业包）清单的数据模型。

工作台是"呈现与默认资源"的维度，不是数据权限边界〔PRD FR-19 / 技术方案 §22〕。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: 内置工作台 ID。
TRADE_PROFILE_ID = "trade"
KUAJIING_PROFILE_ID = "kuajing"


@dataclass(frozen=True)
class ProfileCapability:
    """工作台的一项能力。"""

    key: str
    label: str

    def to_dict(self) -> dict[str, Any]:
        return {"key": self.key, "label": self.label}


@dataclass(frozen=True)
class ProfileManifest:
    """一个工作台的清单描述。"""

    id: str
    name: str
    description: str
    icon: str
    color: str
    capabilities: tuple[ProfileCapability, ...] = ()
    default_personas: tuple[str, ...] = ()
    default_skill_packages: tuple[str, ...] = ()
    knowledge_templates: tuple[str, ...] = ()

    @property
    def installed(self) -> bool:
        """内置工作台视为已安装。"""
        return True

    def capability_keys(self) -> tuple[str, ...]:
        return tuple(item.key for item in self.capabilities)

    def to_dict(self) -> dict[str, Any]:
        """转成接口返回结构。"""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "icon": self.icon,
            "color": self.color,
            "installed": self.installed,
            "capabilities": [item.to_dict() for item in self.capabilities],
            "default_personas": list(self.default_personas),
            "default_skill_packages": list(self.default_skill_packages),
            "knowledge_templates": list(self.knowledge_templates),
        }


@dataclass
class ProfileRegistry:
    """工作台清单注册表。

    只读加载，不做热重载；新增行业包需要重启进程〔技术方案 §22.6〕。
    """

    profiles: dict[str, ProfileManifest] = field(default_factory=dict)

    def list_profiles(self) -> list[ProfileManifest]:
        """按固定顺序返回全部工作台。"""
        return sorted(self.profiles.values(), key=lambda item: item.id)

    def get(self, profile_id: str) -> ProfileManifest | None:
        return self.profiles.get(profile_id)

    def is_installed(self, profile_id: str) -> bool:
        manifest = self.profiles.get(profile_id)
        return manifest is not None and manifest.installed

    def capability_keys(self, profile_id: str) -> tuple[str, ...]:
        """返回某工作台的能力键；未知工作台返回空元组。"""
        manifest = self.profiles.get(profile_id)
        if manifest is None:
            return ()
        return manifest.capability_keys()
