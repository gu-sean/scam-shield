"""RDAP 도메인 생성일 조회 (실제 네트워크 대신 MockTransport)."""

from datetime import UTC, datetime

import httpx

from app import services
from app.domain_age import BOOTSTRAP_URL, RdapDomainAge, parse_bootstrap, parse_registration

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
    from app.domain_age import rdap_domain

    assert rdap_domain("Example.COM") == "example.com"
    assert rdap_domain("한국.kr") == "xn--3e0b707e.kr"  # 한글 도메인도 조회한다
    for odd in ("a%2f..%2fx.com", "a/b.com", "a?b.com", "com", ""):
        assert rdap_domain(odd) is None, odd
