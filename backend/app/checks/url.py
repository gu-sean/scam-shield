"""주소 판정: 주소 규칙 → 위험 목록·생성일 조회"""

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

import psycopg
from psycopg_pool import PoolTimeout

from app import services
from app.detection.domain import analyze_url, extract_host, is_official_host, official_brand, redirect_targets
from app.detection.scoring import risk_level, score
from app.lookups.safe_browsing import ADVISORY_URL, ATTRIBUTION, SafeBrowsingMatch
from app.schemas import CheckUrlRequest, CheckUrlResponse, Reason

log = logging.getLogger(__name__)


BLOCKLIST_MESSAGES = {
    "urlhaus": "악성코드 유포 사이트 목록(URLhaus)에 등록된 주소입니다",
    "user_report": "사용자 신고로 확인된 사기 의심 사이트입니다",
    "manual": "운영자가 확인한 사기 의심 사이트입니다",
    "safe_browsing": "위험 사이트 목록에 등록된 주소입니다",
}


@dataclass
class UrlThreats:
    """URL 하나에 대한 외부 조회 결과 (블랙리스트 + Safe Browsing)"""

    reasons: list[Reason] = field(default_factory=list)
    safe_browsing: SafeBrowsingMatch | None = None
    incomplete: bool = False  # DB가 답하지 않아 위험 목록과 견주지 못함

    @property
    def codes(self) -> list[str]:
        return [r.code for r in self.reasons]


MAX_AGE_LOOKUPS = 3  # 메시지 속 링크가 많아도 생성일은 앞의 몇 개만 조회함 (응답 시간)


AGE_WAIT_SECONDS = 2.0  # 생성일·인증서 조회를 모두 합쳐 기다리는 시간. 링크가 여러 개여도 늘지 않음
# 생성일(+20점)을 알아도 등급이 그대로면 이만큼만 기다림: 가짜 이름으로 이미 '주의'인 주소의 경고를 늦추지 않음
AGE_GRACE_SECONDS = 0.3
MAX_AGE_JOBS = 20
_age_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="domain-age")
_age_jobs: dict[str, Future] = {}  # 호스트 → 조회 중인 일
_age_lock = threading.Lock()


def start_age_lookups(urls: list[str]) -> dict[str, Future]:
    """링크들의 생성일을 한꺼번에 묻기 시작함. 같은 호스트는 한 번만 물음"""
    if services.domain_age is None:
        return {}
    jobs: dict[str, Future] = {}
    for url in urls:
        host = extract_host(url)
        with _age_lock:
            job = _age_jobs.get(host)
            if job is None:
                if len(_age_jobs) >= MAX_AGE_JOBS:  # 너무 밀렸으면 묻지 않고 '못 받은 답'으로 둠
                    job = Future()
                    job.set_exception(FutureTimeout())
                else:
                    job = _age_jobs[host] = _age_pool.submit(_age_job, host, url)
        jobs[url] = job
    return jobs


def _age_job(host: str, url: str) -> Reason | None:
    try:
        return new_domain_reason(url)
    finally:
        with _age_lock:
            _age_jobs.pop(host, None)


def age_reasons(jobs: dict[str, Future], deadline: float) -> tuple[dict[str, Reason], bool]:
    """시한까지 온 답과, 못 받은 답이 있는지. 늦은 답은 조회 캐시에 남아 다음 검사에서 쓰임"""
    found: dict[str, Reason] = {}
    late = False
    for url, job in jobs.items():
        try:
            if reason := job.result(timeout=max(0.0, deadline - time.monotonic())):
                found[url] = reason
        except FutureTimeout:
            late = True
    return found, late


def new_domain_reason(url: str) -> Reason | None:
    """공식 도메인·IP 주소는 조회하지 않음"""
    host = extract_host(url)
    if services.domain_age is None or not host or official_brand(host) or host.replace(".", "").isdigit():
        return None
    registered = services.domain_age.registered_at(host)  # 실패하면 몇 초 걸리므로 한 번만 물음
    if services.domain_age.is_recent(registered):
        return Reason(code="NEW_DOMAIN", message="만든 지 30일이 안 된 주소입니다")
    # 생성일을 아는 오래된 도메인은 인증서를 묻지 않음 (등록일이 더 정확함)
    if services.cert_age is None or registered is not None:
        return None
    if services.cert_age.is_new(host):
        return Reason(code="NEW_CERT", message="보안 인증서를 처음 받은 지 30일이 안 된 사이트입니다")
    return None


PENDING_TTL = 60  # 인증서·위험 목록 조회를 못 마친 판정은 1분만 둠 (다음 검사에서 결과를 반영)

# 확장이 페이지를 보고 보내는 신호. 여기 없는 코드는 무시함 (주소 신호는 서버가 직접 다시 계산)
PAGE_SIGNALS = {
    "PAGE_BRAND_MISMATCH": "유명 기관·회사의 로그인 화면처럼 보이지만 공식 주소가 아닙니다",
    "PAGE_COPIES_BRAND": "유명 기관·회사의 공식 화면을 베낀 것처럼 보입니다",
    "ASKS_ALL_SECRETS": "보안카드 번호를 통째로 입력하라고 합니다. 진짜 은행은 이렇게 묻지 않습니다",
    "FORM_POSTS_ELSEWHERE": "입력한 비밀번호가 다른 사이트로 전송됩니다",
    "BRAND_IN_PATH": "주소 뒤쪽에 유명 기관·회사 이름을 넣은 로그인 화면입니다",
}


def page_reasons(req: CheckUrlRequest) -> list[Reason]:
    """확장이 페이지 안에서 본 신호. 공식 사이트에서는 받지 않음"""
    if is_official_host(extract_host(req.url)):
        return []
    sent = set(req.local_signals)
    return [Reason(code=c, message=m) for c, m in PAGE_SIGNALS.items() if c in sent]


def result_ttl(threats: dict[str, UrlThreats], urls: list[str], late: bool = False) -> float | None:
    ttl = cache_ttl([t.safe_browsing for t in threats.values() if t.safe_browsing])
    if late or any(t.incomplete for t in threats.values()):
        return min(ttl, PENDING_TTL) if ttl is not None else PENDING_TTL
    if services.cert_age and any(services.cert_age.pending(extract_host(u)) for u in urls):
        return min(ttl, PENDING_TTL) if ttl is not None else PENDING_TTL
    return ttl


def lookup_threats(urls: list[str]) -> dict[str, UrlThreats]:
    """블랙리스트는 URL마다, Safe Browsing은 한 번에 묶어서 조회함"""
    found = {u: UrlThreats() for u in urls}
    sb_urls = {u.split("#", 1)[0]: u for u in urls}  # 메시지 속 링크도 '#' 뒤는 Google에 보내지 않음
    try:
        for url, t in found.items():
            if source := services.blocklist.match(url):
                t.reasons.append(Reason(code="BLOCKLIST", message=BLOCKLIST_MESSAGES[source]))
    except (psycopg.Error, PoolTimeout) as e:  # DB가 멈춰도 규칙과 Safe Browsing으로 계속 판정함
        log.warning("위험 목록 조회 실패: %s", type(e).__name__)
        for t in found.values():
            t.incomplete = True
    if services.safe_browsing and urls:
        for sent, m in services.safe_browsing.lookup(list(sb_urls)).items():
            url = sb_urls[sent]
            found[url].safe_browsing = m
            found[url].reasons.append(Reason(code="SAFE_BROWSING", message=m.message))
    return found


def cache_ttl(matches: list[SafeBrowsingMatch]) -> float | None:
    """Safe Browsing 경고는 cacheDuration이 지나면 보여줄 수 없으므로 캐시도 그 안에 끝냄"""
    return min(m.cache_seconds for m in matches) if matches else None


def check_url(req: CheckUrlRequest) -> CheckUrlResponse:
    page = page_reasons(req)
    # 페이지 신호는 보낸 사람이 본 것임. 신호가 없는 다른 사람의 결과와 섞이지 않게 캐시를 나눔
    key = services.cache.key("url", "|".join([req.url, *(r.code for r in page)]))
    if (hit := services.cache.get(key)) is not None:
        return hit.model_copy(update={"cached": True})

    signals = analyze_url(req.url)
    # 공식 사이트의 이동 링크(?url=https://evil.top)는 도착할 주소의 신호도 봄
    for target in redirect_targets(req.url):
        signals += [s for s in analyze_url(target) if s.code not in {x.code for x in signals}]
    reasons = [Reason(code=s.code, message=s.message) for s in signals]
    deadline = time.monotonic() + AGE_WAIT_SECONDS
    ages = start_age_lookups([req.url])
    found = lookup_threats([req.url])
    threats = found[req.url]
    reasons.extend(threats.reasons)
    reasons.extend(page)
    known = [r.code for r in reasons]
    if risk_level(score(known)) == risk_level(score([*known, "NEW_DOMAIN"])):
        deadline = min(deadline, time.monotonic() + AGE_GRACE_SECONDS)
    new, late = age_reasons(ages, deadline)
    reasons.extend(new.values())

    value = score([r.code for r in reasons])
    official = next((s.official for s in signals if s.official), None)
    sb = threats.safe_browsing
    result = CheckUrlResponse(
        risk=risk_level(value),
        score=value,
        reasons=reasons,
        official_url=f"https://{official}" if official else None,
        attribution=[ATTRIBUTION] if sb else [],
        advisory_url=ADVISORY_URL if sb else None,
        learn_more_url=sb.learn_more_url if sb else None,
    )
    services.cache.set(key, result, result_ttl(found, [req.url], late))
    return result
