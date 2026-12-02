"""向量对齐。各提供方返回的维度在这里收成同一长度的单位向量。"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence

_DIM = 64


def deterministic_embed(text: str, dim: int = _DIM) -> list[float]:
    vector = [0.0] * dim
    compact = "".join(ch.lower() for ch in text if not ch.isspace())
    if not compact:
        vector[0] = 1.0
        return fit_vector(vector, dim)
    if len(compact) < 2:
        grams = [compact]
    else:
        grams = [compact[index : index + 2] for index in range(len(compact) - 1)]
    for gram in grams:
        if not gram:
            continue
        digest = hashlib.sha256(gram.encode("utf-8")).digest()
        bucket = int.from_bytes(digest[:2], "big") % dim
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[bucket] += sign
    return fit_vector(vector, dim)


def fit_vector(vector: Sequence[float], dim: int | None) -> list[float]:
    values = [float(item) for item in vector]
    if not values:
        raise ValueError("向量为空")
    if dim is not None and dim > 0:
        if len(values) > dim:
            values = values[:dim]
        elif len(values) < dim:
            values = values + [0.0] * (dim - len(values))
    norm = math.sqrt(sum(item * item for item in values))
    if norm == 0:
        raise ValueError("向量不能全为零")
    return [item / norm for item in values]


def cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    return float(sum(a * b for a, b in zip(left, right, strict=True)))
