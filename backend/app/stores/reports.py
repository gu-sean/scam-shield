"""사용자 신고: 사기 계좌·전화번호 신고와 오탐·미탐 신고.

- 원문은 저장하지 않음. 계좌·번호는 확장이 만든 해시(숫자만 SHA-256), 신고 내용은 마스킹한 앞부분만 둠
- 설치 ID도 그대로 두지 않고 해시로 남김 (같은 사람이 같은 것을 여러 번 신고했는지만 알면 됨)
- 누군가 남의 번호를 신고해 '사기 번호'로 만드는 것을 막으려고, 서로 다른 설치 REPORT_MIN_INSTALLS곳 이상이
  서로 다른 네트워크 REPORT_MIN_INSTALLS곳 이상에서 신고했거나, 운영자가 확인(verified)한 번호만 검사 점수에 반영함
  설치 ID는 클라이언트가 만드는 값이라 혼자서도 여러 개를 지어낼 수 있으므로, 네트워크(IPv4 /24, IPv6 /48)도 셈
  IP 주소는 저장하지 않고 대역의 해시만 둠
- 오탐·미탐 신고는 관리자 검토 대기열(status='pending')에 쌓기만 하고 블랙리스트를 자동으로 바꾸지 않음
"""

from __future__ import annotations

import hashlib
import ipaddress
import logging
from dataclasses import dataclass, field
from typing import Literal, Protocol

import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout

log = logging.getLogger(__name__)

IdentifierKind = Literal["account", "phone"]
FeedbackKind = Literal["false_positive", "false_negative"]
FeedbackTarget = Literal["url", "text"]

REPORT_MIN_INSTALLS = 3
EXCERPT_CHARS = 200

# 보관 기간 (개인정보처리방침과 맞춤). 매일 sync_feeds 작업이 prune_reports로 지움
REVIEWED_FEEDBACK_DAYS = 90  # 검토를 마친 오탐·미탐 신고
PENDING_FEEDBACK_DAYS = 180  # 검토하지 못한 신고도 이 기간이 지나면 지움
VOTE_DAYS = 365  # 번호 신고 한 표의 유효 기간 (지나면 신고 수에서 빠짐)


def reporter_hash(install_id: str) -> str:
    return hashlib.sha256(f"reporter:{install_id}".encode()).hexdigest()


def network_hash(client_ip: str | None) -> str:
    """같은 집·회사·통신사 대역에서 온 신고를 한 곳으로 셈. 주소가 아니면(테스트 등) 그 문자열 자체로 셈"""
    raw = client_ip or "unknown"
    try:
        ip = ipaddress.ip_address(raw)
        prefix = 24 if ip.version == 4 else 48
        raw = str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))
    except ValueError:
        pass
    return hashlib.sha256(f"network:{raw}".encode()).hexdigest()


@dataclass(frozen=True)
class FeedbackItem:
    input_hash: str
    kind: FeedbackKind
    target: FeedbackTarget
    masked_excerpt: str
    reporter: str


class ReportStore(Protocol):
    def report_identifier(self, kind: IdentifierKind, value_hash: str, reporter: str, network: str) -> int:
        """신고를 기록하고, 인정되는 신고 수(서로 다른 설치 수와 네트워크 수 중 작은 값)를 돌려줌"""
        ...

    def any_reported(self, hashes: list[str]) -> bool: ...

    def add_feedback(self, item: FeedbackItem) -> bool:
        """새로 저장했으면 True, 같은 설치가 같은 입력을 이미 신고했으면 False."""
        ...


@dataclass
class MemoryReportStore:
    # (종류, 해시) -> {설치 해시: 첫 신고의 네트워크 해시}. Postgres처럼 설치마다 한 표
    votes: dict[tuple[str, str], dict[str, str]] = field(default_factory=dict)
    verified: set[str] = field(default_factory=set)
    feedback: list[FeedbackItem] = field(default_factory=list)

    def report_identifier(self, kind: IdentifierKind, value_hash: str, reporter: str, network: str) -> int:
        voters = self.votes.setdefault((kind, value_hash), {})
        voters.setdefault(reporter, network)
        return _counted(voters)

    def any_reported(self, hashes: list[str]) -> bool:
        wanted = set(hashes)
        if wanted & self.verified:
            return True
        return any(h in wanted and _counted(v) >= REPORT_MIN_INSTALLS for (_, h), v in self.votes.items())

    def add_feedback(self, item: FeedbackItem) -> bool:
        key = (item.input_hash, item.kind, item.reporter)
        if any((f.input_hash, f.kind, f.reporter) == key for f in self.feedback):
            return False
        self.feedback.append(item)
        return True


def _counted(voters: dict[str, str]) -> int:
    return min(len(voters), len(set(voters.values())))


# 인정되는 신고 수: 서로 다른 설치 수와 서로 다른 네트워크 수 중 작은 값
_COUNT_SQL = "LEAST(count(DISTINCT reporter_hash), count(DISTINCT network_hash))"


class PostgresReportStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def report_identifier(self, kind: IdentifierKind, value_hash: str, reporter: str, network: str) -> int:
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO reported_identifier_vote (kind, value_hash, reporter_hash, network_hash) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
                (kind, value_hash, reporter, network),
            )
            (count,) = conn.execute(
                f"SELECT {_COUNT_SQL} FROM reported_identifier_vote WHERE kind = %s AND value_hash = %s",
                (kind, value_hash),
            ).fetchone()
            conn.execute(
                "INSERT INTO reported_identifier (kind, value_hash, report_count) VALUES (%s, %s, %s) "
                "ON CONFLICT (kind, value_hash) DO UPDATE SET report_count = EXCLUDED.report_count",
                (kind, value_hash, count),
            )
        return int(count)

    def any_reported(self, hashes: list[str]) -> bool:
        if not hashes:
            return False
        try:
            with self.pool.connection() as conn:
                row = conn.execute(
                    "SELECT 1 FROM reported_identifier WHERE value_hash = ANY(%s) "
                    "AND (verified OR report_count >= %s) LIMIT 1",
                    (hashes, REPORT_MIN_INSTALLS),
                ).fetchone()
        except (psycopg.Error, PoolTimeout) as e:  # DB가 멈춰도 글 내용 검사는 계속함
            log.warning("번호 신고 조회 실패: %s", type(e).__name__)
            return False
        return row is not None

    def add_feedback(self, item: FeedbackItem) -> bool:
        with self.pool.connection() as conn:
            cur = conn.execute(
                "INSERT INTO feedback (input_hash, kind, target, masked_excerpt, install_id) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (input_hash, kind, install_id) DO NOTHING",
                (item.input_hash, item.kind, item.target, item.masked_excerpt, item.reporter),
            )
        return cur.rowcount == 1


def prune_reports(pool: ConnectionPool) -> dict[str, int]:
    """보관 기간이 지난 신고를 지우고, 번호별 신고 수를 다시 셈. 운영자가 확인한 번호는 남김"""
    with pool.connection() as conn:
        feedback = conn.execute(
            "DELETE FROM feedback WHERE (status <> 'pending' AND created_at < now() - make_interval(days => %s)) "
            "OR created_at < now() - make_interval(days => %s)",
            (REVIEWED_FEEDBACK_DAYS, PENDING_FEEDBACK_DAYS),
        ).rowcount
        votes = conn.execute(
            "DELETE FROM reported_identifier_vote WHERE created_at < now() - make_interval(days => %s)", (VOTE_DAYS,)
        ).rowcount
        conn.execute(
            f"UPDATE reported_identifier r SET report_count = coalesce(("
            f"  SELECT {_COUNT_SQL} FROM reported_identifier_vote v"
            f"  WHERE v.kind = r.kind AND v.value_hash = r.value_hash"
            f"), 0)"
        )
        identifiers = conn.execute("DELETE FROM reported_identifier WHERE report_count = 0 AND NOT verified").rowcount
    return {"feedback": feedback, "votes": votes, "identifiers": identifiers}
