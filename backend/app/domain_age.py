"""도메인 생성일 조회 (NEW_DOMAIN 신호): RDAP 표준(RFC 9224)으로 키 없이 조회한다.

- 어느 등록기관 서버에 물을지는 IANA 부트스트랩 파일(https://data.iana.org/rdap/dns.json)로 정한다.
  .kr은 KISA의 RDAP 서버(rdap.nic.or.kr)로 연결되므로 KISA WHOIS 오픈API 키가 없어도 된다.
- 서버에 검사 요청이 온 URL만 조회한다 (확장의 1단계가 걸러 낸 의심 주소). 등록기관 서버가 그 도메인 이름을 보게 된다.
- 느리거나 실패하면 None: 생성일을 모른다고 위험하다고 보지 않는다.
- 결과는 도메인마다 하루 캐시한다 (등록일은 바뀌지 않고, 같은 피싱 도메인이 반복해서 들어온다).
"""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime

import httpx

from app.detection.domain import registrable_domain

log = logging.getLogger(__name__)

BOOTSTRAP_URL = "https://data.iana.org/rdap/dns.json"
NEW_DOMAIN_DAYS = 30
CACHE_SECONDS = 86_400
MAX_CACHE = 5_000
TIMEOUT = httpx.Timeout(4.0, connect=3.0)


_DOMAIN = re.compile(r"^[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63})+$")


def rdap_domain(domain: str) -> str | None:
    """RDAP 주소 경로에 넣을 수 있는 도메인으로 바꾼다. 한글 도메인은 퓨니코드(xn--)로 바꾸고,
    '%', '?', '/' 같은 글자가 섞인 이상한 호스트는 조회하지 않는다 (등록기관 서버에 엉뚱한 경로를 묻지 않게)."""
    try:
        ascii_domain = domain.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    return ascii_domain if _DOMAIN.match(ascii_domain) else None


def parse_registration(data: dict) -> datetime | None:
    for event in data.get("events") or []:
        if event.get("eventAction") == "registration" and event.get("eventDate"):
            try:
                return datetime.fromisoformat(event["eventDate"].replace("Z", "+00:00"))
            except ValueError:
                return None
    return None


def parse_bootstrap(data: dict) -> dict[str, str]:
    """TLD → RDAP 기본 주소 (끝에 / 포함)."""
    servers: dict[str, str] = {}
    for tlds, urls in data.get("services") or []:
        https = [u for u in urls if u.startswith("https://")] or urls
        if not https:
            continue
        base = https[0] if https[0].endswith("/") else https[0] + "/"
        for tld in tlds:
            servers[tld.lower()] = base
    return servers


class RdapDomainAge:
    def __init__(self, http: httpx.Client | None = None, now: callable = time.time) -> None:
        self.http = http or httpx.Client(
            timeout=TIMEOUT, follow_redirects=True, headers={"Accept": "application/rdap+json"}
        )
        self.now = now
        self._servers: dict[str, str] = {}
        self._servers_at = 0.0
        self._cache: dict[str, tuple[float, datetime | None]] = {}

    def _server_for(self, domain: str) -> str | None:
        if not self._servers or self.now() - self._servers_at > CACHE_SECONDS:
            resp = self.http.get(BOOTSTRAP_URL)
            resp.raise_for_status()
            self._servers = parse_bootstrap(resp.json())
            self._servers_at = self.now()
        return self._servers.get(domain.rsplit(".", 1)[-1])

    def registered_at(self, host: str) -> datetime | None:
        domain = rdap_domain(registrable_domain(host))
        if domain is None:
            return None
        hit = self._cache.get(domain)
        if hit and self.now() - hit[0] < CACHE_SECONDS:
            return hit[1]
        try:
            server = self._server_for(domain)
            if server is None:
                return None
            resp = self.http.get(f"{server}domain/{domain}")
            # 404 = 등록 안 된 도메인 (또는 서버가 모름). 생성일을 모르는 것으로 둔다
            result = parse_registration(resp.json()) if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError) as e:
            log.info("RDAP 조회 실패 (%s): %s", domain, type(e).__name__)
            return None  # 실패는 캐시하지 않는다
        if len(self._cache) >= MAX_CACHE:
            self._cache.pop(next(iter(self._cache)))
        self._cache[domain] = (self.now(), result)
        return result

    def is_new(self, host: str, days: int = NEW_DOMAIN_DAYS) -> bool:
        return self.is_recent(self.registered_at(host), days)

    def is_recent(self, registered: datetime | None, days: int = NEW_DOMAIN_DAYS) -> bool:
        if registered is None:
            return False
        age = datetime.fromtimestamp(self.now(), UTC) - registered
        return age.days < days
