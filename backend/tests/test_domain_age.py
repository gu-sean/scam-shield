"""RDAP 도메인 생성일 조회 (실제 네트워크 대신 MockTransport)"""

import threading
import time
from datetime import UTC, datetime

import httpx

from app import services
from app.checks import url as url_check
from app.lookups.domain_age import BOOTSTRAP_URL, RdapDomainAge, parse_bootstrap, parse_registration

NOW = datetime(2026, 12, 6, tzinfo=UTC).timestamp()
BOOTSTRAP = {
    "services": [
        [["top", "xyz"], ["http://rdap.example-top.test/", "https://rdap.example-top.test/"]],
        [["kr"], ["https://rdap.nic.or.kr"]],
    ]
}
REGISTERED = {
    "fresh-bank.top": "2026-11-30T00:00:00Z",
    "old-shop.top": "2015-01-01T00:00:00Z",
    "kisa.or.kr": "1996-07-19T15:00:00Z",
}


def make_client(calls: list[str], fail: bool = False) -> RdapDomainAge:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == BOOTSTRAP_URL:
            return httpx.Response(200, json=BOOTSTRAP)
        if fail:
            raise httpx.ConnectTimeout("timeout")
        domain = url.rsplit("/", 1)[-1]
        if domain not in REGISTERED:
            return httpx.Response(404, json={"errorCode": 404})
        return httpx.Response(200, json={"events": [{"eventAction": "registration", "eventDate": REGISTERED[domain]}]})

    return RdapDomainAge(httpx.Client(transport=httpx.MockTransport(handler)), now=lambda: NOW)


def test_parsers():
    assert parse_bootstrap(BOOTSTRAP) == {
        "top": "https://rdap.example-top.test/",
        "xyz": "https://rdap.example-top.test/",
        "kr": "https://rdap.nic.or.kr/",
    }
    assert parse_registration({"events": [{"eventAction": "expiration", "eventDate": "2030-01-01T00:00:00Z"}]}) is None


def test_new_and_old_domains_use_registrable_domain_and_cache():
    calls: list[str] = []
    age = make_client(calls)
    assert age.is_new("login.fresh-bank.top")
    assert age.is_new("fresh-bank.top")  # 캐시
    assert not age.is_new("old-shop.top")
    assert not age.is_new("www.kisa.or.kr")
    assert not age.is_new("unknown.top")  # 404 → 모름
    assert calls.count(BOOTSTRAP_URL) == 1
    assert sum("fresh-bank.top" in c for c in calls) == 1
    assert "https://rdap.nic.or.kr/domain/kisa.or.kr" in calls


def test_failures_are_not_new_and_not_cached():
    calls: list[str] = []
    age = make_client(calls, fail=True)
    assert not age.is_new("fresh-bank.top")
    assert not age.is_new("fresh-bank.top")
    assert sum("fresh-bank.top" in c for c in calls) == 2


def test_unknown_tld_is_skipped():
    calls: list[str] = []
    assert make_client(calls).registered_at("example.unknowntld") is None


def test_check_url_and_text_add_new_domain(client):
    services.domain_age = make_client([])
    body = client.post("/v1/check/url", json={"url": "https://fresh-bank.top/login"}).json()
    assert "NEW_DOMAIN" in [r["code"] for r in body["reasons"]]
    old = client.post("/v1/check/url", json={"url": "https://old-shop.top/"}).json()
    assert "NEW_DOMAIN" not in [r["code"] for r in old["reasons"]]

    text = client.post("/v1/check/text", json={"text": "택배 주소 확인 https://fresh-bank.top/a"}).json()
    plain = client.post("/v1/check/text", json={"text": "택배 주소 확인 https://old-shop.top/a"}).json()
    assert text["score"] == plain["score"] + 20


def test_rdap_domain_normalizes_and_rejects_odd_hosts():
    from app.lookups.domain_age import rdap_domain

    assert rdap_domain("Example.COM") == "example.com"
    assert rdap_domain("한국.kr") == "xn--3e0b707e.kr"  # 한글 도메인도 조회함
    for odd in ("a%2f..%2fx.com", "a/b.com", "a?b.com", "com", ""):
        assert rdap_domain(odd) is None, odd


class SlowAge:
    """등록기관 서버가 늦게 답하는 상황"""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.asked: list[str] = []

    def registered_at(self, host: str) -> datetime:
        self.asked.append(host)
        self.release.wait(10)
        return datetime(2026, 11, 30, tzinfo=UTC)

    def is_recent(self, registered: datetime | None) -> bool:
        return registered is not None


def test_slow_registries_share_one_time_limit(client, monkeypatch):
    monkeypatch.setattr(url_check, "AGE_WAIT_SECONDS", 0.3)
    services.domain_age = slow = SlowAge()
    text = {"text": "확인 https://a-one.top/1 https://b-two.top/2 https://c-three.top/3"}
    began = time.monotonic()
    first = client.post("/v1/check/text", json=text).json()
    took = time.monotonic() - began
    jobs = list(url_check._age_jobs.values())
    assert sorted(slow.asked) == ["a-one.top", "b-two.top", "c-three.top"]  # 한꺼번에 물음
    slow.release.set()
    for job in jobs:
        job.result(timeout=5)
    assert took < 0.8  # 링크마다 따로 기다리면 0.9초를 넘음
    services.cache.clear()  # 1분 캐시가 끝난 뒤
    assert client.post("/v1/check/text", json=text).json()["score"] > first["score"]


def test_late_answer_is_cached_only_briefly():
    assert url_check.result_ttl({}, [], late=True) == url_check.PENDING_TTL
    assert url_check.result_ttl({}, []) is None


def test_too_many_waiting_lookups_are_skipped(monkeypatch):
    monkeypatch.setattr(url_check, "MAX_AGE_JOBS", 0)
    services.domain_age = SlowAge()
    jobs = url_check.start_age_lookups(["https://a-one.top/"])
    assert url_check.age_reasons(jobs, time.monotonic() + 1) == ({}, True)
    assert services.domain_age.asked == []


def test_warning_is_not_delayed_when_age_cannot_change_it(client, monkeypatch):
    monkeypatch.setattr(url_check, "AGE_WAIT_SECONDS", 1.5)
    monkeypatch.setattr(url_check, "AGE_GRACE_SECONDS", 0.05)
    services.domain_age = slow = SlowAge()

    def timed(url: str) -> tuple[float, str]:
        began = time.monotonic()
        risk = client.post("/v1/check/url", json={"url": url}).json()["risk"]
        return time.monotonic() - began, risk

    took, risk = timed("https://paypal-verify.com/")  # 이름만으로 '주의'
    assert risk == "caution" and took < 1.0
    slow.release.set()


def test_age_is_waited_for_when_it_can_change_the_risk(client, monkeypatch):
    monkeypatch.setattr(url_check, "AGE_GRACE_SECONDS", 0.0)
    services.domain_age = slow = SlowAge()
    threading.Timer(0.3, slow.release.set).start()
    url = "https://plain-name.top/"
    # 페이지 신호 20점 + 생성일 20점 = '주의'
    body = client.post("/v1/check/url", json={"url": url, "local_signals": ["FORM_POSTS_ELSEWHERE"]}).json()
    assert "NEW_DOMAIN" in [r["code"] for r in body["reasons"]]
