"""语义检索。分数低于阈值视为未命中。"""

from __future__ import annotations

from dataclasses import dataclass

from waimaoban.kb.embedder import cosine
from waimaoban.kb.texts import MISS_MESSAGE

_QUOTE = 180


@dataclass(frozen=True)
class ScoredChunk:
    kb_id: str
    doc: str
    chunk: int
    quote: str
    score: float


def rank_chunks(
    query: list[float],
    rows: list[tuple[str, str, int, str, list[float]]],
    *,
    top_k: int,
    min_score: float,
) -> tuple[list[ScoredChunk], str]:
    """rows 为 (kb_id, filename, seq, text, vector)。"""
    scored: list[ScoredChunk] = []
    for kb_id, filename, seq, text, vector in rows:
        score = cosine(query, vector)
        if score < min_score:
            continue
        scored.append(
            ScoredChunk(
                kb_id=kb_id,
                doc=filename or "未命名文档",
                chunk=seq,
                quote=text.strip().replace("\n", " ")[:_QUOTE],
                score=score,
            )
        )
    scored.sort(key=lambda item: (-item.score, item.doc, item.chunk))
    kept = scored[:top_k]
    if not kept:
        return [], MISS_MESSAGE
    return kept, ""
