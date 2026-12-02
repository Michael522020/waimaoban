"""按标题优先分块，默认 800 字、重叠 100 字。"""

from __future__ import annotations

import re

_HEADING = re.compile(r"(?=^#{1,6}[ \t]+\S)", re.MULTILINE)
_SIZE = 800
_OVERLAP = 100


def clean_text(raw: str) -> str:
    text = raw.replace("\x00", " ").replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n")]
    compact: list[str] = []
    blank = False
    for line in lines:
        if not line:
            if compact and not blank:
                compact.append("")
            blank = True
            continue
        blank = False
        compact.append(line)
    return "\n".join(compact).strip()


def chunk_text(raw: str, *, size: int = _SIZE, overlap: int = _OVERLAP) -> list[str]:
    text = clean_text(raw)
    if not text:
        return []
    sections = [part.strip() for part in _HEADING.split(text) if part.strip()]
    if not sections:
        sections = [text]
    chunks: list[str] = []
    buffer = ""
    for section in sections:
        pieces = _windows(section, size, overlap) if len(section) > size else [section]
        for piece in pieces:
            if not buffer:
                buffer = piece
                continue
            if len(buffer) + 1 + len(piece) <= size:
                buffer = f"{buffer}\n{piece}"
                continue
            chunks.append(buffer)
            tail = buffer[-overlap:].strip() if overlap else ""
            buffer = f"{tail}\n{piece}".strip() if tail else piece
    if buffer.strip():
        chunks.append(buffer.strip())
    return [item for item in chunks if item]


def _windows(text: str, size: int, overlap: int) -> list[str]:
    step = max(1, size - overlap)
    pieces: list[str] = []
    start = 0
    while start < len(text):
        pieces.append(text[start : start + size])
        if start + size >= len(text):
            break
        start += step
    return pieces
