"""知识库：上传后异步摄取，检索只看已完成的分块。"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import shutil
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from waimaoban.config import Settings
from waimaoban.db import Database, get_expert, get_model, list_models
from waimaoban.db.kb import (
    KbChunkRecord,
    KbDocRecord,
    KnowledgeBaseRecord,
    delete_kb_doc,
    dumps_index,
    find_doc_by_hash,
    get_doc_by_job,
    get_kb_doc,
    get_knowledge_base,
    insert_kb_doc,
    insert_knowledge_base,
    list_chunks_for_base,
    list_docs_for_base,
    list_knowledge_bases,
    list_open_docs,
    replace_chunks,
    set_doc_status,
    set_embed_dim,
    set_knowledge_base_shared,
)
from waimaoban.errors import ConfigError
from waimaoban.kb.embedder import FakeEmbedder, fit_vector
from waimaoban.kb.ingest import prepare_chunks
from waimaoban.kb.search import ScoredChunk, rank_chunks
from waimaoban.kb.texts import MISS_MESSAGE
from waimaoban.llm import LLMRunner

logger = logging.getLogger("waimaoban.kb")

_MAX_BYTES = 50 * 1024 * 1024
_TOP_K = 5
_MIN_SCORE = 0.2
_BATCH = 16
_ALLOWED = frozenset({".pdf", ".docx", ".md", ".markdown", ".txt"})


@dataclass(frozen=True)
class UploadResult:
    doc: KbDocRecord
    duplicate: bool


class KnowledgeService:
    def __init__(
        self,
        database: Database,
        settings: Settings,
        runner: LLMRunner,
        embedder: FakeEmbedder | None = None,
    ) -> None:
        self._database = database
        self._settings = settings
        self._runner = runner
        self._embedder = embedder
        self._tasks: set[asyncio.Task[None]] = set()
        self._lock = asyncio.Lock()

    def use_embedder(self, embedder: FakeEmbedder) -> None:
        self._embedder = embedder

    async def startup(self) -> None:
        await self._rebuild_all()
        async with self._database.acquire() as connection:
            pending = await list_open_docs(connection)
        for record in pending:
            self._spawn(record.id)

    async def shutdown(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def create_base(
        self,
        *,
        owner_id: str,
        name: str,
        shared: bool,
        embedding_model_id: str,
        allow_share: bool,
    ) -> KnowledgeBaseRecord:
        title = name.strip()
        if not title:
            raise ConfigError("请填写知识库名称")
        if len(title) > 40:
            raise ConfigError("知识库名称不能超过 40 个字")
        if shared and not allow_share:
            raise ConfigError("只有管理员可以把知识库共享给其他用户")
        model_id = embedding_model_id.strip() or await self._default_model()
        await self._require_model(model_id)
        record = KnowledgeBaseRecord(
            id=str(uuid.uuid4()),
            name=title,
            owner_id=owner_id,
            shared=shared,
            embedding_model_id=model_id,
            embed_dim=0,
            created_at=datetime.now(UTC).isoformat(),
        )
        async with self._database.acquire() as connection:
            await insert_knowledge_base(connection, record)
        return record

    async def list_bases(self, viewer_id: str | None) -> list[KnowledgeBaseRecord]:
        async with self._database.acquire() as connection:
            return await list_knowledge_bases(connection, viewer_id)

    async def set_shared(self, kb_id: str, shared: bool, *, allow_share: bool) -> None:
        if not allow_share:
            raise ConfigError("只有管理员可以把知识库共享给其他用户")
        async with self._database.acquire() as connection:
            record = await get_knowledge_base(connection, kb_id, None)
            if record is None:
                raise ConfigError("知识库不存在")
            await set_knowledge_base_shared(connection, kb_id, shared)

    async def visible_base(self, kb_id: str, viewer_id: str | None) -> KnowledgeBaseRecord | None:
        async with self._database.acquire() as connection:
            return await get_knowledge_base(connection, kb_id, viewer_id)

    async def accept_upload(
        self,
        *,
        base: KnowledgeBaseRecord,
        owner_id: str,
        filename: str,
        payload: bytes,
    ) -> UploadResult:
        if base.owner_id != owner_id:
            raise ConfigError("只能向自己的知识库上传文档")
        safe_name = _filename(filename)
        if len(payload) == 0:
            raise ConfigError("文档是空的")
        if len(payload) > _MAX_BYTES:
            raise ConfigError("文档不能超过 50MB")
        digest = hashlib.sha256(payload).hexdigest()
        async with self._lock:
            async with self._database.acquire() as connection:
                existing = await find_doc_by_hash(connection, base.id, digest)
            if existing is not None and existing.status in {"pending", "running", "done"}:
                return UploadResult(doc=existing, duplicate=True)
            doc_id = str(uuid.uuid4())
            job_id = str(uuid.uuid4())
            destination = self._doc_dir(base.id, doc_id) / safe_name
            await asyncio.to_thread(_write_bytes, destination, payload)
            record = KbDocRecord(
                id=doc_id,
                kb_id=base.id,
                file=str(destination),
                hash=digest,
                owner_id=owner_id,
                created_at=datetime.now(UTC).isoformat(),
                status="pending",
                job_id=job_id,
                filename=safe_name,
            )
            async with self._database.acquire() as connection:
                await insert_kb_doc(connection, record)
        self._spawn(doc_id)
        return UploadResult(doc=record, duplicate=False)

    async def list_docs(self, kb_id: str) -> list[KbDocRecord]:
        async with self._database.acquire() as connection:
            return await list_docs_for_base(connection, kb_id)

    async def job(self, job_id: str, viewer_id: str | None) -> KbDocRecord | None:
        async with self._database.acquire() as connection:
            record = await get_doc_by_job(connection, job_id)
            if record is None:
                return None
            base = await get_knowledge_base(connection, record.kb_id, viewer_id)
        if base is None:
            return None
        return record

    async def remove_doc(self, base: KnowledgeBaseRecord, doc_id: str, owner_id: str) -> bool:
        if base.owner_id != owner_id:
            raise ConfigError("只能删除自己知识库里的文档")
        async with self._database.acquire() as connection:
            record = await get_kb_doc(connection, doc_id)
            if record is None or record.kb_id != base.id:
                return False
            await delete_kb_doc(connection, doc_id)
        await asyncio.to_thread(_discard_dir, self._doc_dir(base.id, doc_id))
        await self._write_index(base.id)
        return True

    async def search(
        self,
        user_id: str,
        query: str,
        kb_ids: Sequence[str] | None = None,
        *,
        top_k: int = _TOP_K,
    ) -> tuple[list[ScoredChunk], str]:
        text = query.strip()
        if not text:
            raise ConfigError("请输入检索内容")
        limit = min(max(top_k, 1), 20)
        async with self._database.acquire() as connection:
            bases = await list_knowledge_bases(connection, user_id)
        wanted = {item for item in kb_ids} if kb_ids else None
        chosen = [item for item in bases if item.owner_id == user_id or item.shared]
        if wanted is not None:
            chosen = [item for item in chosen if item.id in wanted]
        ready = [item for item in chosen if item.embed_dim > 0]
        if not ready:
            return [], MISS_MESSAGE
        grouped: dict[tuple[str, int], list[KnowledgeBaseRecord]] = {}
        for item in ready:
            grouped.setdefault((item.embedding_model_id, item.embed_dim), []).append(item)
        found: list[ScoredChunk] = []
        for (model_id, dim), members in grouped.items():
            query_vector = (await self._embed(model_id, [text], dim))[0]
            rows: list[tuple[str, str, int, str, list[float]]] = []
            for item in members:
                loaded = await self._load_rows(item.id)
                rows.extend(loaded)
            hits, _reason = rank_chunks(query_vector, rows, top_k=limit, min_score=_MIN_SCORE)
            found.extend(hits)
        found.sort(key=lambda item: (-item.score, item.doc, item.chunk))
        kept = found[:limit]
        if not kept:
            return [], MISS_MESSAGE
        return kept, ""

    async def has_ready_for_owner(self, owner_id: str) -> bool:
        async with self._database.acquire() as connection:
            bases = await list_knowledge_bases(connection, owner_id)
        for item in bases:
            if (item.owner_id == owner_id or item.shared) and item.embed_dim > 0:
                return True
        return False

    async def owner_of_expert(self, expert_id: str) -> str | None:
        async with self._database.acquire() as connection:
            expert = await get_expert(connection, expert_id)
        if expert is None:
            return None
        return expert.owner_id

    def _spawn(self, doc_id: str) -> None:
        task = asyncio.create_task(self._ingest(doc_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _ingest(self, doc_id: str) -> None:
        try:
            async with self._database.acquire() as connection:
                record = await get_kb_doc(connection, doc_id)
                base = None
                if record is not None:
                    base = await get_knowledge_base(connection, record.kb_id, None)
                if record is None or base is None:
                    return
                await set_doc_status(connection, doc_id, "running")
            path = Path(record.file)
            exists = await asyncio.to_thread(path.is_file)
            if not exists:
                await self._fail(doc_id, "摄取文件已丢失")
                return
            chunks = await asyncio.to_thread(prepare_chunks, path)
            vectors = await self._embed(base.embedding_model_id, chunks, base.embed_dim)
            dim = len(vectors[0]) if vectors else 0
            paired = [(index + 1, vectors[index], chunks[index]) for index in range(len(chunks))]
            async with self._database.acquire() as connection:
                await replace_chunks(connection, doc_id, paired)
                if base.embed_dim <= 0 and dim > 0:
                    await set_embed_dim(connection, base.id, dim)
                await set_doc_status(connection, doc_id, "done")
            await self._write_index(base.id)
        except asyncio.CancelledError:
            raise
        except ConfigError as exc:
            await self._fail(doc_id, exc.message)
        except Exception as exc:
            logger.warning("摄取失败：%s", type(exc).__name__, exc_info=exc)
            await self._fail(doc_id, "摄取失败，请稍后重试")

    async def _fail(self, doc_id: str, message: str) -> None:
        async with self._database.acquire() as connection:
            await set_doc_status(connection, doc_id, "failed", message)

    async def _embed(self, model_id: str, texts: list[str], dim: int) -> list[list[float]]:
        vectors: list[list[float]] = []
        target = dim or None
        for start in range(0, len(texts), _BATCH):
            batch = texts[start : start + _BATCH]
            if self._embedder is not None:
                raw = await asyncio.to_thread(self._embedder.embed, batch)
            else:
                raw = await self._runner.embed(model_id, batch, dim=target)
            for item in raw:
                fitted = fit_vector(item, target)
                if target is None:
                    target = len(fitted)
                vectors.append(fitted)
        if len(vectors) != len(texts):
            raise ConfigError("向量化结果不完整")
        return vectors

    async def _load_rows(self, kb_id: str) -> list[tuple[str, str, int, str, list[float]]]:
        path = self._index_path(kb_id)
        if not path.is_file():
            await self._write_index(kb_id)
        if not path.is_file():
            return []

        def _read() -> list[tuple[str, str, int, str, list[float]]]:
            payload = json.loads(path.read_text(encoding="utf-8"))
            chunks = payload.get("chunks") if isinstance(payload, dict) else None
            if not isinstance(chunks, list):
                return []
            rows: list[tuple[str, str, int, str, list[float]]] = []
            for item in chunks:
                if not isinstance(item, dict):
                    continue
                vector = item.get("vector")
                text = item.get("text")
                if not isinstance(vector, list) or not isinstance(text, str):
                    continue
                filename = item.get("filename")
                seq = item.get("seq")
                rows.append(
                    (
                        kb_id,
                        str(filename or ""),
                        int(seq or 0),
                        text,
                        [float(value) for value in vector],
                    )
                )
            return rows

        return await asyncio.to_thread(_read)

    async def _write_index(self, kb_id: str) -> None:
        async with self._database.acquire() as connection:
            chunks = await list_chunks_for_base(connection, kb_id)
            base = await get_knowledge_base(connection, kb_id, None)
        dim = base.embed_dim if base is not None else 0
        body = dumps_index(dim, [_chunk_payload(item) for item in chunks])
        path = self._index_path(kb_id)
        await asyncio.to_thread(_write_text, path, body)

    async def _rebuild_all(self) -> None:
        async with self._database.acquire() as connection:
            bases = await list_knowledge_bases(connection, None)
        for base in bases:
            await self._write_index(base.id)

    async def _default_model(self) -> str:
        async with self._database.acquire() as connection:
            models = await list_models(connection)
        # 优先选名字含 "embed" 的记录（如 nomic-embed-text）；聊天模型做嵌入会在摄取时静默失败。
        for item in reversed(models):
            if "embed" in item.model_name.lower():
                return item.id
        raise ConfigError(
            "请先登记向量嵌入模型（如 Ollama 的 nomic-embed-text），聊天模型不能用于文档向量化"
        )

    async def _require_model(self, model_id: str) -> None:
        async with self._database.acquire() as connection:
            record = await get_model(connection, model_id)
        if record is None:
            raise ConfigError("向量模型不存在")

    def _index_path(self, kb_id: str) -> Path:
        return self._settings.data_dir / "kb_index" / f"{kb_id}.json"

    def _doc_dir(self, kb_id: str, doc_id: str) -> Path:
        return self._settings.data_dir / "kb_files" / kb_id / doc_id


def _chunk_payload(item: KbChunkRecord) -> dict[str, object]:
    return {
        "doc_id": item.doc_id,
        "seq": item.seq,
        "filename": item.filename,
        "text": item.text,
        "vector": item.vector,
    }


def _filename(raw: str) -> str:
    name = Path(raw).name.strip()
    if not name or name in {".", ".."}:
        raise ConfigError("请上传有效的文档")
    suffix = Path(name).suffix.lower()
    if suffix not in _ALLOWED:
        raise ConfigError("只支持 PDF、Word（docx）、Markdown 和 TXT")
    if len(name) > 120:
        name = name[-120:]
    return name


def _write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _discard_dir(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, ignore_errors=True)
