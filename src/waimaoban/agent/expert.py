"""专家聚合根。工作区在创建时建立，软删后保留目录。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from waimaoban.db import ExpertRecord
from waimaoban.errors import ConfigError


@dataclass(frozen=True)
class Expert:
    id: str
    owner_id: str
    name: str
    soul_md: str
    persona: str
    model_id: str | None
    workspace_path: str
    shared: bool
    status: str
    created_at: str
    updated_at: str

    @classmethod
    def from_record(cls, record: ExpertRecord) -> Expert:
        return cls(
            id=record.id,
            owner_id=record.owner_id,
            name=record.name,
            soul_md=record.soul_md,
            persona=record.persona,
            model_id=record.model_id,
            workspace_path=record.workspace_path,
            shared=record.shared,
            status=record.status,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )

    def ensure_workspace(self, agents_dir: Path) -> None:
        """创建工作区。已有 SOUL.md 时不覆盖。"""
        soul = self.workspace_root(agents_dir) / "SOUL.md"
        soul.parent.mkdir(parents=True, exist_ok=True)
        if not soul.exists():
            soul.write_text(self.soul_md, encoding="utf-8")

    def save_soul(self, agents_dir: Path) -> None:
        soul = self.workspace_root(agents_dir) / "SOUL.md"
        soul.parent.mkdir(parents=True, exist_ok=True)
        soul.write_text(self.soul_md, encoding="utf-8")

    def workspace_root(self, agents_dir: Path) -> Path:
        """绝对路径直接校验；相对路径相对数据目录解析，禁止逃出 agents/。"""
        raw = Path(self.workspace_path)
        base = agents_dir.resolve()
        root = raw.resolve() if raw.is_absolute() else (base.parent / raw).resolve()
        if root == base or not root.is_relative_to(base):
            raise ConfigError("专家工作区路径无效")
        return root
