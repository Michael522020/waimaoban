"""跨境包的本地存储：跟踪卡、周报检索、素材哈希和用量。"""

from __future__ import annotations

import asyncio
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from waimaoban.config import Settings
from waimaoban.db import Database
from waimaoban.errors import ConfigError
from waimaoban.kuajing.guard import refusal_text
from waimaoban.kuajing.pack import (
    MissingVideoProvider,
    MockVideoProvider,
    RenderedClip,
    build_script,
    classify_comments,
    inspect_site,
    score_factors,
    seo_drafts,
    timeline_jobs,
    write_plan,
)
from waimaoban.kuajing.radar import (
    Signal,
    build_signals,
    parse_signal_csv,
    should_alert,
    weekly_report,
)

VideoProvider = MissingVideoProvider | MockVideoProvider


class KuajingService:
    def __init__(self, database: Database, settings: Settings) -> None:
        self._database = database
        self._settings = settings
        self._video: VideoProvider = MissingVideoProvider()
        self.probe = None

    def use_video(self, provider: VideoProvider) -> None:
        self._video = provider

    async def add_card(self, owner_id: str, keyword: str, category: str = "") -> dict[str, object]:
        text = keyword.strip()
        if not text:
            raise ConfigError("请填写要跟踪的关键词")
        card_id = str(uuid.uuid4())
        now = datetime.now(UTC).isoformat()
        async with self._database.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO radar_cards (id, owner_id, keyword, category, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (card_id, owner_id, text, category.strip(), now),
            )
            await connection.commit()
        return {"id": card_id, "keyword": text, "category": category.strip(), "created_at": now}

    async def list_cards(self, owner_id: str) -> list[dict[str, object]]:
        async with self._database.acquire() as connection:
            cursor = await connection.execute(
                """
                SELECT id, keyword, category, created_at
                FROM radar_cards
                WHERE owner_id = ?
                ORDER BY created_at DESC
                """,
                (owner_id,),
            )
            rows = await cursor.fetchall()
        return [
            {
                "id": str(row["id"]),
                "keyword": str(row["keyword"]),
                "category": str(row["category"]),
                "created_at": str(row["created_at"]),
            }
            for row in rows
        ]

    async def import_csv(self, owner_id: str, card_id: str, payload: str) -> dict[str, object]:
        card = await self._card(owner_id, card_id)
        imported = parse_signal_csv(payload)
        signals = build_signals(imported)
        previous = await self._latest_values(card_id)
        now = datetime.now(UTC).isoformat()
        async with self._database.acquire() as connection:
            for item in signals:
                await connection.execute(
                    """
                    INSERT INTO radar_signals (
                        id, card_id, dimension, value, missing, note, observed_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(uuid.uuid4()),
                        card_id,
                        item.dimension,
                        item.value,
                        1 if item.missing else 0,
                        item.note,
                        now,
                    ),
                )
            await connection.commit()
        report = weekly_report(str(card["keyword"]), signals)
        await self._index_report(card_id, report)
        alerts = [
            item.dimension
            for item in signals
            if should_alert(previous.get(item.dimension), item.value)
        ]
        return {"report": report, "alerts": alerts}

    async def report(self, owner_id: str, card_id: str) -> dict[str, object]:
        card = await self._card(owner_id, card_id)
        signals = await self._signals(card_id)
        if not signals:
            signals = build_signals({})
        return weekly_report(str(card["keyword"]), signals)

    async def search_reports(self, owner_id: str, query: str) -> list[str]:
        text = query.strip()
        if not text:
            raise ConfigError("请输入检索词")
        try:
            async with self._database.acquire() as connection:
                cursor = await connection.execute(
                    """
                    SELECT radar_reports_fts.card_id
                    FROM radar_reports_fts
                    JOIN radar_cards ON radar_cards.id = radar_reports_fts.card_id
                    WHERE MATCH(radar_reports_fts.body) AGAINST (? IN BOOLEAN MODE)
                      AND radar_cards.owner_id = ?
                    """,
                    (text, owner_id),
                )
                rows = await cursor.fetchall()
        except sqlite3.OperationalError as exc:
            raise ConfigError("检索词无法解析") from exc
        return [str(row["card_id"]) for row in rows]

    async def save_clip(self, owner_id: str, expert_id: str, script: str) -> dict[str, object]:
        refused = refusal_text(script)
        if refused is not None:
            raise ConfigError(refused)
        try:
            clip = await self._video.render(script)
        except ConfigError:
            raise
        return await self._store_clip(owner_id, expert_id, clip)

    async def _store_clip(
        self, owner_id: str, expert_id: str, clip: RenderedClip
    ) -> dict[str, object]:
        folder = self._settings.agents_dir / (expert_id or "shared") / "media"
        asset_id = str(uuid.uuid4())
        path = folder / f"{asset_id}.txt"

        def _write() -> None:
            folder.mkdir(parents=True, exist_ok=True)
            path.write_bytes(clip.content)

        await asyncio.to_thread(_write)
        now = datetime.now(UTC).isoformat()
        async with self._database.acquire() as connection:
            await connection.execute(
                """
                INSERT INTO media_assets (
                    id, owner_id, expert_id, kind, path, sha256, provider, units, created_at
                )
                VALUES (?, ?, ?, 'video', ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    owner_id,
                    expert_id,
                    str(path),
                    clip.sha256,
                    clip.provider,
                    clip.units,
                    now,
                ),
            )
            await connection.execute(
                """
                INSERT INTO video_usage (id, owner_id, provider, units, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (str(uuid.uuid4()), owner_id, clip.provider, clip.units, now),
            )
            await connection.commit()
        return {
            "id": asset_id,
            "sha256": clip.sha256,
            "provider": clip.provider,
            "units": clip.units,
            "path": str(path),
        }

    async def usage(self, owner_id: str) -> dict[str, object]:
        async with self._database.acquire() as connection:
            cursor = await connection.execute(
                """
                SELECT provider, SUM(units) AS units
                FROM video_usage
                WHERE owner_id = ?
                GROUP BY provider
                """,
                (owner_id,),
            )
            rows = await cursor.fetchall()
        items: list[dict[str, object]] = []
        total = 0.0
        for row in rows:
            units = float(row["units"] or 0)
            total += units
            items.append({"provider": str(row["provider"]), "units": units})
        return {"items": items, "total": total}

    def plan_files(self, folder: Path, keyword: str, values: dict[str, float]) -> dict[str, object]:
        scored = score_factors(values)
        raw_score = scored.get("score")
        score = float(raw_score) if isinstance(raw_score, int | float) else 0.0
        threshold = scored.get("threshold")
        limit = float(threshold) if isinstance(threshold, int | float) else 70.0
        if score < limit:
            return {"created": False, "score": scored, "files": [], "contents": [], "reminders": []}
        files = write_plan(folder, keyword, score)
        contents = [
            {"name": path.name, "text": path.read_text(encoding="utf-8")} for path in files
        ]
        return {
            "created": True,
            "score": scored,
            "files": [path.name for path in files],
            "contents": contents,
            "reminders": timeline_jobs(keyword),
        }

    async def _card(self, owner_id: str, card_id: str) -> dict[str, object]:
        async with self._database.acquire() as connection:
            cursor = await connection.execute(
                """
                SELECT id, keyword, category, created_at
                FROM radar_cards
                WHERE id = ? AND owner_id = ?
                """,
                (card_id, owner_id),
            )
            row = await cursor.fetchone()
        if row is None:
            raise ConfigError("跟踪卡不存在")
        return {"id": row["id"], "keyword": row["keyword"], "category": row["category"]}

    async def _latest_values(self, card_id: str) -> dict[str, float]:
        async with self._database.acquire() as connection:
            cursor = await connection.execute(
                """
                SELECT dimension, value, missing FROM radar_signals
                WHERE card_id = ? AND missing = 0
                ORDER BY observed_at DESC
                """,
                (card_id,),
            )
            rows = await cursor.fetchall()
        found: dict[str, float] = {}
        for row in rows:
            dimension = str(row["dimension"])
            if dimension not in found and row["value"] is not None:
                found[dimension] = float(row["value"])
        return found

    async def _signals(self, card_id: str) -> list[Signal]:
        values = await self._latest_values(card_id)
        if not values:
            return []
        return build_signals(values)

    async def _index_report(self, card_id: str, report: dict[str, object]) -> None:
        dimensions = report.get("dimensions")
        lines = [str(report.get("keyword") or "")]
        if isinstance(dimensions, list):
            for item in dimensions:
                if not isinstance(item, dict):
                    continue
                if item.get("missing"):
                    lines.append(f"{item.get('dimension')}：该维度数据缺失")
                else:
                    lines.append(f"{item.get('dimension')}：{item.get('value')}")
        body = "\n".join(lines)
        async with self._database.acquire() as connection:
            await connection.execute("DELETE FROM radar_reports_fts WHERE card_id = ?", (card_id,))
            await connection.execute(
                "INSERT INTO radar_reports_fts (card_id, body) VALUES (?, ?)",
                (card_id, body),
            )
            await connection.commit()


__all__ = [
    "KuajingService",
    "build_script",
    "classify_comments",
    "inspect_site",
    "seo_drafts",
]
