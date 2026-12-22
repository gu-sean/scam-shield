"""인증서 첫 발급일 조회 (NEW_CERT 신호): 등록일(RDAP)을 모르는 도메인의 나이를 어림한다.

- .io·.de·.cn처럼 RDAP 서버가 없거나 조회에 실패한 도메인만 묻는다. 인증서 투명성 로그 검색(crt.sh, 키 없음).
- crt.sh는 2~15초 걸리고 502·시간 초과도 잦다(그래서 몇 번 다시 묻는다).
  응답을 오래 붙잡지 않도록 뒤에서 조회하고 WAIT_SECONDS까지만 기다린다.
  그 안에 안 끝나면 이번에는 모르는 것으로 두고(pending), 다음 검사부터 결과를 쓴다.
- 오래된 도메인도 이제야 https를 켰을 수 있으므로 '새 도메인'이라고 하지 않고 '인증서를 처음 받은 지'라고 알린다.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import UTC, datetime

import httpx

from app.detection.domain import registrable_domain
from app.domain_age import CACHE_SECONDS, MAX_CACHE, NEW_DOMAIN_DAYS, rdap_domain

log = logging.getLogger(__name__)

CRT_SH_URL = "https://crt.sh/"
WAIT_SECONDS = 1.5
LOOKUP_SECONDS = 20.0  # 조회 한 건의 전체 시간 상한
ATTEMPTS = 3
RETRY_PAUSE = 3.0
RETRY_SECONDS = 600  # 실패하거나 기록이 없으면 이만큼 뒤에 다시 묻는다
MAX_BYTES = 512_000  # 기록이 이보다 많으면 오래 쓴 도메인이다. 다 읽지 않는다 (서버 메모리)
MAX_PENDING = 20
OLD = datetime(2000, 1, 1, tzinfo=UTC)


def first_issued(entries: list[dict]) -> datetime | None:
    dates = []
    for e in entries:
        try:
            dates.append(datetime.fromisoformat(e["not_before"]).replace(tzinfo=UTC))
        except (KeyError, TypeError, ValueError):
            continue
    return min(dates, default=None)


class CertAge:
    def __init__(
        self,
        http: httpx.Client | None = None,
        now: callable = time.time,
        wait_seconds: float = WAIT_SECONDS,
        retry_pause: float = RETRY_PAUSE,
    ) -> None:
        self.http = http or httpx.Client(timeout=httpx.Timeout(LOOKUP_SECONDS, connect=5.0))
        self.now = now
        self.wait_seconds = wait_seconds
        self.retry_pause = retry_pause
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cert-age")
        self._lock = threading.Lock()
        self._pending: dict[str, Future] = {}
        self._cache: dict[str, tuple[float, datetime | None]] = {}  # (만료 시각, 첫 발급일)

    def _fetch(self, domain: str) -> datetime | None:
        deadline = time.monotonic() + LOOKUP_SECONDS
        body = bytearray()
        with self.http.stream("GET", CRT_SH_URL, params={"q": domain, "output": "json"}) as resp:
            resp.raise_for_status()
            for part in resp.iter_bytes():
                body += part
                if len(body) > MAX_BYTES:
                    return OLD
                if time.monotonic() > deadline:
                    raise httpx.ReadTimeout("전체 시간 초과")
        data = json.loads(body)
        return first_issued(data) if isinstance(data, list) else None

    def _lookup(self, domain: str) -> datetime | None:
        result = None
        try:
            for attempt in range(1, ATTEMPTS + 1):
                try:
                    result = self._fetch(domain)
                    break
                except (httpx.HTTPError, ValueError) as e:
                    log.info("인증서 기록 조회 실패 %d/%d (%s): %s", attempt, ATTEMPTS, domain, type(e).__name__)
                    if attempt < ATTEMPTS:
                        time.sleep(self.retry_pause)
        finally:
            with self._lock:
                if len(self._cache) >= MAX_CACHE:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[domain] = (self.now() + (CACHE_SECONDS if result else RETRY_SECONDS), result)
                self._pending.pop(domain, None)
        return result

    def is_new(self, host: str, days: int = NEW_DOMAIN_DAYS) -> bool:
        domain = rdap_domain(registrable_domain(host))
        if domain is None:
            return False
        with self._lock:
            hit = self._cache.get(domain)
            if hit and self.now() < hit[0]:
                return self._is_recent(hit[1], days)
            future = self._pending.get(domain)
            if future is None:
                if len(self._pending) >= MAX_PENDING:
                    return False
                future = self._pending[domain] = self._pool.submit(self._lookup, domain)
        try:
            return self._is_recent(future.result(timeout=self.wait_seconds), days)
        except FutureTimeout:
            return False

    def pending(self, host: str) -> bool:
        """아직 조회 중인지. 이때 나온 판정은 오래 캐시하지 않는다"""
        with self._lock:
            return rdap_domain(registrable_domain(host)) in self._pending

    def _is_recent(self, issued: datetime | None, days: int) -> bool:
        return issued is not None and (datetime.fromtimestamp(self.now(), UTC) - issued).days < days
