"""검사 결과 합치기: 위험하다고 나온 글에 있던 계좌·전화번호를 며칠 동안 센다.

- '신고'(app.reports)와 달리 사용자가 누르지 않아도 쌓이므로 더 조심해서 다룬다.
  · 글 내용만으로 '주의' 이상이 나온 검사만 센다. 이 신호나 신고 이력 때문에 올라간 점수는 빼고 본다
    (한 번 찍힌 번호가 스스로 표를 불리지 않게).
  · 번호는 숫자 자리가 뻔해 SHA-256만으로는 되짚을 수 있다. 서버 비밀값으로 HMAC을 한 번 더 씌워 저장한다.
  · 설치·네트워크 값도 번호마다 다르게 만든다: 한 사람이 어떤 번호들을 검사했는지 DB만 보고는 이을 수 없다.
- 서로 다른 설치·네트워크 SIGHTING_MIN곳 이상이어야 신호가 된다 (설치 ID를 지어내는 조작 막기, reports와 같은 셈).
- 점수는 +20이라 이 신호만으로는 '주의'가 되지 않는다. 여러 구매자가 같은 판매자의 글을 검사했을 수도 있다.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from dataclasses import dataclass, field
from typing import Protocol

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

log = logging.getLogger(__name__)

SIGHTING_DAYS = 7
SIGHTING_MIN = 3


@dataclass(frozen=True)
class Checker:
    """검사한 곳. 둘 다 이미 해시한 값이다 (reports.reporter_hash, reports.network_hash)."""

    reporter: str
    network: str


@dataclass(frozen=True)
class SightingRow:
    value_key: str
    reporter_key: str
    network_key: str


class SightingKeys:
    def __init__(self, secret: str) -> None:
        self._secret = secret.encode()

    def _mac(self, *parts: str) -> str:
        return hmac.new(self._secret, "|".join(parts).encode(), hashlib.sha256).hexdigest()

    def value(self, value_hash: str) -> str:
        return self._mac("value", value_hash)

    def row(self, value_hash: str, who: Checker) -> SightingRow:
        return SightingRow(
            self.value(value_hash),
            self._mac("reporter", value_hash, who.reporter),
            self._mac("network", value_hash, who.network),
        )


class SightingStore(Protocol):
    def record(self, hashes: list[str], who: Checker) -> None: ...

    def any_seen(self, hashes: list[str]) -> bool: ...


@dataclass
class MemorySightingStore:
    keys: SightingKeys = field(default_factory=lambda: SightingKeys("memory"))
    now: callable = time.time
    # 번호 -> {설치: (네트워크, 본 시각)}
    rows: dict[str, dict[str, tuple[str, float]]] = field(default_factory=dict)

    def record(self, hashes: list[str], who: Checker) -> None:
        for h in hashes:
            row = self.keys.row(h, who)
            self.rows.setdefault(row.value_key, {})[row.reporter_key] = (row.network_key, self.now())

    def any_seen(self, hashes: list[str]) -> bool:
        since = self.now() - SIGHTING_DAYS * 86_400
        for h in hashes:
            recent = {r: net for r, (net, at) in self.rows.get(self.keys.value(h), {}).items() if at >= since}
            if min(len(recent), len(set(recent.values()))) >= SIGHTING_MIN:
                return True
        return False


class PostgresSightingStore:
    """DB 오류는 검사를 막지 않는다: 기록을 건너뛰고 '본 적 없음'으로 답한다."""

    def __init__(self, pool: ConnectionPool, keys: SightingKeys) -> None:
        self.pool = pool
        self.keys = keys

    def record(self, hashes: list[str], who: Checker) -> None:
        if not hashes:
            return
        rows = [self.keys.row(h, who) for h in hashes]
        try:
            with self.pool.connection() as conn, conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO identifier_sighting (value_key, reporter_key, network_key) VALUES (%s, %s, %s) "
                    "ON CONFLICT (value_key, reporter_key) "
                    "DO UPDATE SET network_key = EXCLUDED.network_key, seen_at = now()",
                    [(r.value_key, r.reporter_key, r.network_key) for r in rows],
                )
        except (psycopg.Error, PoolTimeout) as e:
            log.warning("검사 결과 집계 저장 실패: %s", type(e).__name__)

    def any_seen(self, hashes: list[str]) -> bool:
        if not hashes:
            return False
        try:
            with self.pool.connection() as conn:
                row = conn.execute(
                    "SELECT 1 FROM identifier_sighting WHERE value_key = ANY(%s) "
                    "AND seen_at > now() - make_interval(days => %s) GROUP BY value_key "
                    "HAVING LEAST(count(*), count(DISTINCT network_key)) >= %s LIMIT 1",
                    ([self.keys.value(h) for h in hashes], SIGHTING_DAYS, SIGHTING_MIN),
                ).fetchone()
        except (psycopg.Error, PoolTimeout) as e:
            log.warning("검사 결과 집계 조회 실패: %s", type(e).__name__)
            return False
        return row is not None


def prune_sightings(pool: ConnectionPool) -> int:
    with pool.connection() as conn:
        return conn.execute(
            "DELETE FROM identifier_sighting WHERE seen_at < now() - make_interval(days => %s)", (SIGHTING_DAYS,)
        ).rowcount
