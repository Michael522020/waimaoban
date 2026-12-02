"""从 PDF、Word、Markdown 和 TXT 抽出纯文本。"""

from __future__ import annotations

import logging
from pathlib import Path

from waimaoban.errors import ConfigError

logger = logging.getLogger("waimaoban.kb")

_TEXT_SUFFIXES = frozenset({".md", ".markdown", ".txt"})


def read_document(path: Path) -> str:
    suffix = path.suffix.lower()
    try:
        if suffix == ".pdf":
            return _pdf(path)
        if suffix == ".docx":
            return _docx(path)
        if suffix in _TEXT_SUFFIXES:
            return _plain(path)
    except ConfigError:
        raise
    except Exception as exc:
        logger.warning("文档解析失败：%s", type(exc).__name__)
        raise ConfigError("文档无法解析，请确认文件没有损坏") from exc
    raise ConfigError("只支持 PDF、Word（docx）、Markdown 和 TXT")


def _pdf(path: Path) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(str(path))
    except PdfReadError as exc:
        raise ConfigError("PDF 无法读取") from exc
    if reader.is_encrypted:
        raise ConfigError("不能摄取加密的 PDF")
    pages: list[str] = []
    for page in reader.pages:
        extracted = page.extract_text()
        if isinstance(extracted, str) and extracted.strip():
            pages.append(extracted)
    return "\n".join(pages)


def _docx(path: Path) -> str:
    from docx import Document

    document = Document(str(path))
    parts = [paragraph.text for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(" ".join(cells))
    return "\n".join(parts)


def _plain(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gbk"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    raise ConfigError("文本编码无法识别，请使用 UTF-8 或 GBK")
