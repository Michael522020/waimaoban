"""把磁盘上的文档清洗并切成可向量化的块。"""

from __future__ import annotations

from pathlib import Path

from waimaoban.errors import ConfigError
from waimaoban.kb.chunk import chunk_text
from waimaoban.kb.parse import read_document


def prepare_chunks(path: Path) -> list[str]:
    chunks = chunk_text(read_document(path))
    if not chunks:
        raise ConfigError("文档里没有可用文本")
    return chunks
