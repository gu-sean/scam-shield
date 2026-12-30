"""사례 저장소: scam_case(문서) + case_chunk(청크·임베딩). 검색은 pgvector 코사인 거리."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from psycopg_pool import ConnectionPool

from app.ai.embedding import cosine
from app.cases.chunking import Chunk
from app.schemas import ScamType


@dataclass(frozen=True)
class CaseDoc:
    title: str
    source_name: str  # 예: "금융위원회 (정책브리핑)"
    source_url: str
    license: str
    published_at: date | None
    scam_type: ScamType  # 문서 대표 유형 (청크 유형 중 가장 많은 것)


@dataclass(frozen=True)
class ChunkHit:
    title: str
    source: str
    url: str
    scam_type: ScamType
    content: str
    similarity: float


def fingerprint(text: str) -> str:
    """공백·기호를 뺀 본문 해시. 여러 부처가 같은 보도자료를 올린 경우를 걸러냄"""
    return hashlib.sha256(re.sub(r"[\W_]+", "", text).encode()).hexdigest()


def _vec(v: list[float]) -> str:
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


class CaseStore(Protocol):
    def has_url(self, url: str) -> bool: ...

    def has_fingerprint(self, fp: str) -> bool: ...

    def add(self, doc: CaseDoc, fp: str, chunks: list[Chunk], embeddings: list[list[float]]) -> int: ...

    def search(self, embedding: list[float], k: int) -> list[ChunkHit]: ...

    def count_chunks(self) -> int: ...


@dataclass
class MemoryCaseStore:
    docs: list[tuple[CaseDoc, str]] = field(default_factory=list)
    chunks: list[tuple[int, Chunk, list[float]]] = field(default_factory=list)

    def has_url(self, url: str) -> bool:
        return any(d.source_url == url for d, _ in self.docs)

    def has_fingerprint(self, fp: str) -> bool:
        return any(f == fp for _, f in self.docs)

    def add(self, doc: CaseDoc, fp: str, chunks: list[Chunk], embeddings: list[list[float]]) -> int:
        self.docs.append((doc, fp))
        doc_id = len(self.docs) - 1
        self.chunks.extend((doc_id, c, e) for c, e in zip(chunks, embeddings, strict=True))
        return doc_id

    def search(self, embedding: list[float], k: int) -> list[ChunkHit]:
        scored = sorted(((cosine(embedding, e), i, c) for i, c, e in self.chunks), key=lambda t: -t[0])
        hits: list[ChunkHit] = []
        for sim, i, c in scored[:k]:
            d = self.docs[i][0]
            hits.append(ChunkHit(d.title, d.source_name, d.source_url, c.scam_type, c.content, sim))
        return hits

    def count_chunks(self) -> int:
        return len(self.chunks)


class PostgresCaseStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def has_url(self, url: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM scam_case WHERE source_url = %s", (url,)).fetchone() is not None

    def has_fingerprint(self, fp: str) -> bool:
        with self.pool.connection() as conn:
            return conn.execute("SELECT 1 FROM scam_case WHERE fingerprint = %s", (fp,)).fetchone() is not None

    def add(self, doc: CaseDoc, fp: str, chunks: list[Chunk], embeddings: list[list[float]]) -> int:
        with self.pool.connection() as conn, conn.transaction():
            row = conn.execute(
                """
                INSERT INTO scam_case (scam_type, title, source_name, source_url, license, published_at, fingerprint)
                VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id
                """,
                (doc.scam_type, doc.title, doc.source_name, doc.source_url, doc.license, doc.published_at, fp),
            ).fetchone()
            assert row is not None
            case_id = row[0]
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO case_chunk (case_id, scam_type, content, embedding) VALUES (%s, %s, %s, %s::vector)",
                    [(case_id, c.scam_type, c.content, _vec(e)) for c, e in zip(chunks, embeddings, strict=True)],
                )
        return case_id

    def search(self, embedding: list[float], k: int) -> list[ChunkHit]:
        v = _vec(embedding)
        with self.pool.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.title, c.source_name, c.source_url, ch.scam_type, ch.content,
                       1 - (ch.embedding <=> %s::vector) AS similarity
                FROM case_chunk ch JOIN scam_case c ON c.id = ch.case_id
                ORDER BY ch.embedding <=> %s::vector
                LIMIT %s
                """,
                (v, v, k),
            ).fetchall()
        return [ChunkHit(*r[:5], float(r[5])) for r in rows]

    def count_chunks(self) -> int:
        with self.pool.connection() as conn:
            row = conn.execute("SELECT count(*) FROM case_chunk").fetchone()
        return int(row[0]) if row else 0
