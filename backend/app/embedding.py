"""문장 임베딩. 운영은 bge-m3(1024차원, 한국어 지원)를 ONNX로 CPU에서 돌리고, 테스트는 가짜 임베더를 쓴다.

bge-m3 ONNX 파일은 약 2.3GB이며 처음 한 번 Hugging Face에서 내려받아 MODEL_CACHE_DIR에 둔다.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Protocol

EMBED_DIM = 1024
BGE_M3 = "BAAI/bge-m3"
MODEL_CACHE_DIR = Path(__file__).resolve().parent.parent / ".models"


class Embedder(Protocol):
    dim: int

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def bge_m3_downloaded(cache_dir: Path = MODEL_CACHE_DIR) -> bool:
    """모델 파일이 이미 있는지. 서버 시작 중에 2.3GB를 몰래 내려받지 않으려고 확인한다."""
    return any(cache_dir.glob("**/onnx/model.onnx_data"))


class BgeM3Embedder:
    """fastembed가 bge-m3를 기본 목록에 두지 않아 공식 ONNX 파일을 사용자 모델로 등록해 쓴다."""

    dim = EMBED_DIM

    def __init__(self, cache_dir: Path = MODEL_CACHE_DIR, threads: int | None = None) -> None:
        from fastembed import TextEmbedding
        from fastembed.common.model_description import ModelSource, PoolingType

        if BGE_M3 not in {m["model"] for m in TextEmbedding.list_supported_models()}:
            TextEmbedding.add_custom_model(
                model=BGE_M3,
                pooling=PoolingType.CLS,  # bge-m3 dense 벡터는 [CLS] 토큰 + L2 정규화
                normalization=True,
                sources=ModelSource(hf=BGE_M3),
                dim=EMBED_DIM,
                model_file="onnx/model.onnx",
                additional_files=["onnx/model.onnx_data"],
                license="mit",
                size_in_gb=2.27,
            )
        self._model = TextEmbedding(model_name=BGE_M3, cache_dir=str(cache_dir), threads=threads)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [vec.tolist() for vec in self._model.embed(list(texts), batch_size=8)]


class HashEmbedder:
    """테스트용. 글자 2-gram을 해시해 벡터로 만든다. 겹치는 글자가 많을수록 코사인 유사도가 높다."""

    def __init__(self, dim: int = EMBED_DIM) -> None:
        self.dim = dim

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._one(t) for t in texts]

    def _one(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        s = re.sub(r"\s+", "", text)
        for i in range(len(s) - 1):
            h = int.from_bytes(hashlib.blake2b(s[i : i + 2].encode(), digest_size=4).digest(), "big")
            vec[h % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
