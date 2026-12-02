"""分块、解析和确定性检索。"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from docx import Document

from waimaoban.errors import ConfigError
from waimaoban.kb.chunk import chunk_text
from waimaoban.kb.embedder import FakeEmbedder
from waimaoban.kb.ingest import prepare_chunks
from waimaoban.kb.parse import read_document
from waimaoban.kb.search import rank_chunks
from waimaoban.kb.texts import MISS_MESSAGE
from waimaoban.llm.providers.ollama import OllamaProvider
from waimaoban.llm.providers.openai_compatible import OpenAICompatibleProvider


def test_headings_stay_together_until_the_size_limit() -> None:
    text = "# 甲\n短句甲\n# 乙\n短句乙"
    chunks = chunk_text(text)
    assert len(chunks) == 1
    assert "短句甲" in chunks[0]
    assert "短句乙" in chunks[0]


def test_long_section_overlaps() -> None:
    body = "海运" * 500
    chunks = chunk_text(f"# 报价\n{body}", size=800, overlap=100)
    assert len(chunks) >= 2
    assert chunks[0].startswith("# 报价")
    assert chunks[0][-80:] in chunks[1]


def test_pdf_docx_and_text_round_trip(tmp_path: Path) -> None:
    pdf = tmp_path / "floor.pdf"
    pdf.write_bytes(_pdf("FOB Shanghai floor price is 1200 USD per container"))
    assert "1200 USD" in read_document(pdf)

    docx = tmp_path / "quote.docx"
    document = Document()
    document.add_paragraph("海运整箱报价底线是每个集装箱 1200 美元")
    document.save(docx)
    assert "1200" in read_document(docx)

    note = tmp_path / "note.md"
    note.write_text("# 报价\n\n海运整箱报价底线\n", encoding="utf-8")
    chunks = prepare_chunks(note)
    assert chunks
    assert "海运整箱报价底线" in chunks[0]


def test_empty_document_is_rejected(tmp_path: Path) -> None:
    empty = tmp_path / "empty.txt"
    empty.write_text("   \n", encoding="utf-8")
    with pytest.raises(ConfigError, match="文档里没有可用文本"):
        prepare_chunks(empty)


def test_deterministic_embedder_hits_related_text_and_misses_weather() -> None:
    embedder = FakeEmbedder()
    quote = "海运整箱报价底线是每个集装箱 1200 美元，上海港出运。"
    rows = [("kb", "报价.txt", 1, quote, embedder.embed([quote])[0])]
    hits, reason = rank_chunks(
        embedder.embed(["海运整箱报价底线"])[0],
        rows,
        top_k=5,
        min_score=0.2,
    )
    assert reason == ""
    assert hits[0].doc == "报价.txt"
    assert hits[0].chunk == 1
    assert "1200" in hits[0].quote
    misses, message = rank_chunks(
        embedder.embed(["今天天气怎么样"])[0],
        rows,
        top_k=5,
        min_score=0.2,
    )
    assert misses == []
    assert message == MISS_MESSAGE


@pytest.mark.asyncio
async def test_openai_embeddings_keep_input_order() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/embeddings"
        assert request.headers["authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 4.0]},
                    {"index": 0, "embedding": [3.0, 0.0]},
                ]
            },
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OpenAICompatibleProvider(
            api_key="secret",
            base_url="http://stub/v1",
            client=client,
        )
        vectors = await provider.embed(["甲", "乙"], "embed-model")
    assert vectors == [[3.0, 0.0], [0.0, 4.0]]


@pytest.mark.asyncio
async def test_ollama_embed_falls_back_when_batch_route_is_missing() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/embed":
            return httpx.Response(404, json={"error": "missing"})
        assert request.url.path == "/api/embeddings"
        return httpx.Response(200, json={"embedding": [1.0, 0.0]})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        provider = OllamaProvider(base_url="http://stub", client=client)
        vectors = await provider.embed(["甲", "乙"], "nomic")
    assert vectors == [[1.0, 0.0], [1.0, 0.0]]


def _pdf(text: str) -> bytes:
    stream = b"BT /F1 18 Tf 72 720 Td (" + text.encode("latin-1") + b") Tj ET"
    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Count 1 /Kids [3 0 R] >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n"
        ),
        b"4 0 obj << /Length "
        + str(len(stream)).encode("ascii")
        + b" >> stream\n"
        + stream
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for item in objects:
        offsets.append(len(body))
        body.extend(item)
    xref = len(body)
    body.extend(f"xref\n0 {len(offsets)}\n".encode("ascii"))
    body.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        body.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    trailer = (
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\n"
        f"startxref\n{xref}\n%%EOF\n"
    )
    body.extend(trailer.encode("ascii"))
    return bytes(body)
