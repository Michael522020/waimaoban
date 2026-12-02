"""按专家隔离的长期记忆：写入、检索、导入导出。"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from waimaoban.config import Settings
from waimaoban.db import (
    Database,
    MemoryRecord,
    delete_memory,
    get_memory,
    insert_memory,
    list_all_memories,
    list_memories,
    search_memories,
    search_memories_like,
)
from waimaoban.errors import ConfigError

logger = logging.getLogger("waimaoban.memory")

_KINDS = frozenset({"fact", "preference", "event"})
_GRAMS = 16


@dataclass(frozen=True)
class MemoryHit:
    id: str
    content: str
    kind: str
    created_at: str
    score: float


class MemoryService:
    def __init__(self, database: Database, settings: Settings, expert_id: str) -> None:
        self._database = database
        self._settings = settings
        self.expert_id = expert_id

    async def write(self, content: str, kind: str) -> str:
        text = content.strip()
        if not text:
            raise ConfigError("记忆内容不能为空")
        if kind not in _KINDS:
            raise ConfigError("记忆类型无效")
        record = MemoryRecord(
            id=str(uuid.uuid4()),
            expert_id=self.expert_id,
            content=text[:500],
            kind=kind,
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_memory(connection, record)
        return record.id

    async def search(self, query: str, top_k: int = 5) -> list[MemoryHit]:
        text = query.strip()
        if not text:
            return []
        size = min(top_k, 20) if top_k > 0 else 5
        now = datetime.now(UTC)
        match = build_fts_query(text)
        scored: list[tuple[float, MemoryRecord]] = []
        if match is not None:
            try:
                async with self._database.acquire() as connection:
                    found = await search_memories(
                        connection,
                        self.expert_id,
                        match,
                        limit=50,
                    )
            except sqlite3.OperationalError:
                logger.warning("记忆全文检索失败，改用包含匹配")
                found = []
            scored = [
                (combine_score(item.bm25, item.record.created_at, now), item.record)
                for item in found
            ]
        if not scored:
            async with self._database.acquire() as connection:
                like_rows = await search_memories_like(
                    connection,
                    self.expert_id,
                    text[:80],
                    limit=50,
                )
            scored = [(combine_score(0.0, item.created_at, now), item) for item in like_rows]
        scored.sort(key=lambda item: item[0], reverse=True)
        return [
            MemoryHit(
                id=record.id,
                content=record.content,
                kind=record.kind,
                created_at=record.created_at,
                score=score,
            )
            for score, record in scored[:size]
        ]

    async def page(
        self,
        *,
        limit: int,
        offset: int,
        viewer_id: str | None = None,
    ) -> tuple[list[MemoryRecord], int]:
        async with self._database.acquire() as connection:
            return await list_memories(
                connection,
                self.expert_id,
                limit=limit,
                offset=offset,
                viewer_id=viewer_id,
            )

    async def delete(self, memory_id: str, *, viewer_id: str | None = None) -> bool:
        async with self._database.acquire() as connection:
            return await delete_memory(
                connection,
                self.expert_id,
                memory_id,
                viewer_id=viewer_id,
            )

    async def export_jsonl(self, *, viewer_id: str | None = None) -> str:
        async with self._database.acquire() as connection:
            records = await list_all_memories(
                connection,
                self.expert_id,
                viewer_id=viewer_id,
            )
        lines = [_dump(record) for record in records]
        text = "\n".join(lines)
        if text:
            text += "\n"
        await asyncio.to_thread(_write_text, self._jsonl_path(), text)
        return text

    async def import_jsonl(self) -> int:
        path = self._jsonl_path()
        if not await asyncio.to_thread(path.is_file):
            raise ConfigError("记忆文件不存在")
        raw = await asyncio.to_thread(path.read_text, encoding="utf-8")
        inserted = 0
        async with self._database.acquire() as connection:
            for line in raw.splitlines():
                record = _load_line(line, self.expert_id)
                if record is None:
                    continue
                existing = await get_memory(connection, self.expert_id, record.id)
                if existing is not None:
                    continue
                try:
                    await insert_memory(connection, record)
                except sqlite3.IntegrityError:
                    continue
                inserted += 1
        return inserted

    def _jsonl_path(self) -> Path:
        root = _workspace(self._settings.agents_dir, self.expert_id)
        return root / "memory.jsonl"


def build_fts_query(text: str) -> str | None:
    """把查询切成三字片段，用 OR 交给 trigram 索引。"""
    cleaned = "".join(ch for ch in text if ch.isalnum())
    if len(cleaned) < 3:
        return None
    grams: list[str] = []
    seen: set[str] = set()
    if len(cleaned) <= 12:
        grams.append(f'"{cleaned}"')
        seen.add(cleaned)
    for index in range(len(cleaned) - 2):
        gram = cleaned[index : index + 3]
        if gram in seen:
            continue
        seen.add(gram)
        grams.append(f'"{gram}"')
        if len(grams) >= _GRAMS:
            break
    if not grams:
        return None
    return " OR ".join(grams)


def combine_score(bm25: float, created_at: str, now: datetime) -> float:
    """bm25 越小越相关；再叠加越新越高的时间分。"""
    try:
        created = datetime.fromisoformat(created_at)
    except ValueError:
        created = datetime(1970, 1, 1, tzinfo=UTC)
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    age_days = max((now - created).total_seconds() / 86400, 0.0)
    recency = 1.0 / (1.0 + age_days)
    return (-bm25) + recency


def _workspace(agents_dir: Path, expert_id: str) -> Path:
    if not expert_id or any(part in expert_id for part in ("/", "\\", "..")):
        raise ConfigError("专家不存在")
    root = (agents_dir / expert_id).resolve()
    base = agents_dir.resolve()
    if root == base or not root.is_relative_to(base):
        raise ConfigError("专家工作区路径无效")
    return root


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _dump(record: MemoryRecord) -> str:
    return json.dumps(
        {
            "id": record.id,
            "content": record.content,
            "kind": record.kind,
            "created_at": record.created_at,
        },
        ensure_ascii=False,
    )


def _load_line(line: str, expert_id: str) -> MemoryRecord | None:
    text = line.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    content = parsed.get("content")
    kind = parsed.get("kind")
    if not isinstance(content, str) or kind not in _KINDS:
        return None
    body = content.strip()
    if not body:
        return None
    memory_id = parsed.get("id")
    created_at = parsed.get("created_at")
    if not isinstance(memory_id, str) or not memory_id.strip():
        memory_id = str(uuid.uuid4())
    if not isinstance(created_at, str) or not created_at.strip():
        created_at = datetime.now(UTC).isoformat()
    return MemoryRecord(
        id=memory_id.strip(),
        expert_id=expert_id,
        content=body[:500],
        kind=str(kind),
        created_at=created_at,
    )
