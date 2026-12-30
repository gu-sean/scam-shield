"""피싱·악성 URL 블랙리스트 저장소.

매칭 규칙
- URL 전체가 같으면 일치 (url_hash)
- 호스트 단위 일치는 그 호스트가 한 사람만 쓰는 전용 호스트일 때만 허용함 (host_level)
  docs.google.com, github.com 같은 공유 호스트나 공식 브랜드 도메인을 호스트 단위로 막으면
  정상 페이지 전체가 위험으로 표시되기 때문

확장에는 호스트 SHA-256의 앞 8자리(prefix)만 내려보냄. 확장은 방문한 호스트의 prefix가
목록에 있을 때만 서버에 묻기 때문에, 방문 기록 전체를 서버로 보내지 않음
"""

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, Protocol
from urllib.parse import urlsplit, urlunsplit

from psycopg_pool import ConnectionPool

from app.detection.domain import extract_host, official_brand
from app.stores.db import open_pool

log = logging.getLogger(__name__)

Source = Literal["urlhaus", "safe_browsing", "user_report", "manual"]
PREFIX_HEX_LEN = 8  # 4바이트. 충돌하면 서버가 전체 URL로 다시 확인함

# 여러 사용자가 콘텐츠를 올리는 호스트. URL 전체 일치로만 막음
SHARED_HOSTS = frozenset(
    {
        "docs.google.com",
        "drive.google.com",
        "sites.google.com",
        "forms.gle",
        "storage.googleapis.com",
        "firebasestorage.googleapis.com",
        "github.com",
        "raw.githubusercontent.com",
        "gist.github.com",
        "objects.githubusercontent.com",
        "gitlab.com",
        "bitbucket.org",
        "bit.ly",
        "t.co",
        "tinyurl.com",
        "dropbox.com",
        "dl.dropboxusercontent.com",
        "onedrive.live.com",
        "1drv.ms",
        "cdn.discordapp.com",
        "pastebin.com",
        "mediafire.com",
        "we.tl",
        "blog.naver.com",
        "cafe.naver.com",
        "tistory.com",
    }
)


def normalize_url(url: str) -> str:
    """대소문자, 기본 포트, fragment 차이를 없앤 비교용 URL."""
    if "://" not in url:
        url = "http://" + url
    try:
        parts = urlsplit(url.strip())
    except ValueError:  # "http://[" 같은 깨진 주소
        return url.strip().split("#", 1)[0]
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    try:
        port = parts.port
    except ValueError:  # 'about:blank', 'javascript:x', 포트가 65535를 넘는 주소
        port = None
    netloc = host if port in (None, 80, 443) else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))


def url_hash(url: str) -> str:
    return hashlib.sha256(normalize_url(url).encode()).hexdigest()


def host_hash(host: str) -> str:
    return hashlib.sha256(host.encode()).hexdigest()


def is_host_blockable(host: str) -> bool:
    if not host or host in SHARED_HOSTS or any(host.endswith("." + h) for h in SHARED_HOSTS):
        return False
    return official_brand(host) is None


@dataclass(frozen=True)
class Entry:
    url: str
    source: Source

    @property
    def host(self) -> str:
        return extract_host(self.url)


class BlocklistStore(Protocol):
    def match(self, url: str) -> Source | None: ...
    def upsert(self, entries: list[Entry]) -> int: ...
    def prune(self, older_than_days: int) -> int: ...
    def host_prefixes(self) -> list[str]: ...


class MemoryBlocklistStore:
    """테스트와 DB 없는 로컬 실행용."""

    def __init__(self) -> None:
        self._urls: dict[str, Source] = {}
        self._hosts: dict[str, Source] = {}

    def match(self, url: str) -> Source | None:
        if (src := self._urls.get(url_hash(url))) is not None:
            return src
        return self._hosts.get(extract_host(url))

    def upsert(self, entries: list[Entry]) -> int:
        for e in entries:
            self._urls[url_hash(e.url)] = e.source
            if is_host_blockable(e.host):
                self._hosts[e.host] = e.source
        return len(entries)

    def prune(self, older_than_days: int) -> int:
        return 0

    def host_prefixes(self) -> list[str]:
        return sorted({host_hash(h)[:PREFIX_HEX_LEN] for h in self._hosts})


class PostgresBlocklistStore:
    def __init__(self, pool: ConnectionPool) -> None:
        self.pool = pool

    def match(self, url: str) -> Source | None:
        with self.pool.connection() as conn:
            row = conn.execute(
                "SELECT source FROM blocklist_url WHERE url_hash = %s OR (host_level AND domain = %s) LIMIT 1",
                (url_hash(url), extract_host(url)),
            ).fetchone()
        return row[0] if row else None

    def upsert(self, entries: list[Entry]) -> int:
        if not entries:
            return 0
        rows = [(url_hash(e.url), e.host, e.source, is_host_blockable(e.host)) for e in entries]
        with self.pool.connection() as conn, conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO blocklist_url (url_hash, domain, source, host_level)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (url_hash) DO UPDATE SET last_seen = now()
                """,
                rows,
            )
        return len(rows)

    def prune(self, older_than_days: int) -> int:
        """피드에서 사라진 지 오래된 항목 삭제. 사용자 신고와 수동 등록은 남김"""
        with self.pool.connection() as conn:
            cur = conn.execute(
                """
                DELETE FROM blocklist_url
                WHERE source IN ('urlhaus', 'safe_browsing')
                  AND last_seen < now() - make_interval(days => %s)
                """,
                (older_than_days,),
            )
            return cur.rowcount

    def host_prefixes(self) -> list[str]:
        with self.pool.connection() as conn:
            hosts = [r[0] for r in conn.execute("SELECT DISTINCT domain FROM blocklist_url WHERE host_level")]
        return sorted({host_hash(h)[:PREFIX_HEX_LEN] for h in hosts})


def open_postgres_store(database_url: str, timeout: float = 3.0) -> PostgresBlocklistStore | None:
    """DB에 연결되면 Postgres 저장소를, 아니면 None을 돌려줌 (서버는 메모리 저장소로 계속 동작)"""
    pool = open_pool(database_url, "blocklist", timeout)
    return PostgresBlocklistStore(pool) if pool else None


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
