"""인증서 첫 발급일 조회 (실제 네트워크 대신 MockTransport)와 확장이 보낸 페이지 신호."""

import threading
from datetime import UTC, datetime

import httpx
import pytest

from app import services
from app.checks.url import PAGE_SIGNALS
from app.detection.scoring import WEIGHTS
from app.lookups.cert_age import ATTEMPTS, MAX_BYTES, CertAge, first_issued
from tests.test_domain_age import make_client

NOW = datetime(2026, 12, 22, tzinfo=UTC).timestamp()
NEW = [{"not_before": "2026-12-20T00:00:00"}, {"not_before": "2026-12-21T00:00:00"}]
OLD = [{"not_before": "2026-12-20T00:00:00"}, {"not_before": "2019-01-01T00:00:00"}]


def make_cert(answer, calls: list[str] | None = None, wait: float = 5.0) -> CertAge:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request.url.params["q"])
        return answer() if callable(answer) else httpx.Response(200, json=answer)

    return CertAge(
        httpx.Client(transport=httpx.MockTransport(handler)), now=lambda: NOW, wait_seconds=wait, retry_pause=0
    )


def test_first_issued_uses_oldest_and_skips_broken_entries():
    assert first_issued(OLD).year == 2019
    assert first_issued([{}, {"not_before": None}, {"not_before": "x"}]) is None


def test_new_old_and_unknown():
    calls: list[str] = []
    cert = make_cert(NEW, calls)
    assert cert.is_new("login.fresh.io") and cert.is_new("fresh.io")
    assert calls == ["fresh.io"]  # 등록 도메인으로 한 번만
    assert not make_cert(OLD).is_new("old.io")
    assert not make_cert([]).is_new("none.io")
    assert not make_cert(lambda: httpx.Response(502)).is_new("down.io")
    assert not make_cert(lambda: httpx.Response(200, text="<html>")).is_new("html.io")


def test_many_records_mean_old_domain():
    big = lambda: httpx.Response(200, content=b"[" + b" " * MAX_BYTES + b"]")  # noqa: E731
    assert not make_cert(big).is_new("big.io")


def test_failure_is_not_asked_again_right_away():
    calls: list[str] = []
    cert = make_cert(lambda: httpx.Response(502), calls)
    cert.is_new("down.io")
    cert.is_new("down.io")
    assert calls == ["down.io"] * ATTEMPTS


def test_temporary_error_is_retried():
    answers = [httpx.Response(502), httpx.Response(200, json=NEW)]
    assert make_cert(lambda: answers.pop(0)).is_new("flaky.io")


def test_slow_lookup_does_not_block_and_is_used_next_time(client):
    release = threading.Event()

    def slow() -> httpx.Response:
        release.wait(10)
        return httpx.Response(200, json=NEW)

    services.domain_age = make_client([])
    services.cert_age = make_cert(slow, wait=0.05)
    url = {"url": "https://shop.example.unknowntld/"}
    first = client.post("/v1/check/url", json=url).json()
    assert "NEW_CERT" not in [r["code"] for r in first["reasons"]]
    assert services.cert_age.pending("example.unknowntld")
    future = services.cert_age._pending["example.unknowntld"]
    release.set()
    future.result(timeout=5)
    services.cache.clear()  # 1분 캐시가 끝난 뒤
    second = client.post("/v1/check/url", json=url).json()
    assert "NEW_CERT" in [r["code"] for r in second["reasons"]]


def test_known_registration_date_skips_cert_lookup(client):
    calls: list[str] = []
    services.domain_age = make_client([])
    services.cert_age = make_cert(NEW, calls)
    body = client.post("/v1/check/url", json={"url": "https://old-shop.top/"}).json()
    assert calls == [] and body["reasons"] == []


def _codes(client, url: str, signals: list[str]) -> tuple[str, list[str]]:
    body = client.post("/v1/check/url", json={"url": url, "local_signals": signals}).json()
    return body["risk"], [r["code"] for r in body["reasons"]]


def test_page_signals_have_weights():
    assert all(WEIGHTS[c] > 0 for c in PAGE_SIGNALS)


@pytest.mark.parametrize("code", ["PAGE_BRAND_MISMATCH", "PAGE_COPIES_BRAND", "ASKS_ALL_SECRETS"])
def test_strong_page_signal_warns_on_clean_address(client, code):
    assert _codes(client, "https://small-shop.example.com/a/login.php", [code]) == ("caution", [code])


def test_weak_or_unknown_page_signals_do_not_warn_alone(client):
    url = "https://small-shop.example.com/b"
    assert _codes(client, url, ["FORM_POSTS_ELSEWHERE"])[0] == "low"
    # 주소 신호는 서버가 다시 계산하므로 보낸 대로 믿지 않음
    assert _codes(client, url, ["BLOCKLIST", "TYPOSQUAT", "NOPE"]) == ("low", [])


def test_page_signals_do_not_leak_into_other_users_cache(client):
    url = "https://small-shop.example.com/c"
    assert _codes(client, url, ["PAGE_BRAND_MISMATCH"])[0] == "caution"
    assert _codes(client, url, []) == ("low", [])


def test_page_signals_are_ignored_on_official_sites(client):
    for url in ("https://nid.naver.com/login", "https://www.hometax.go.kr/login", "https://portal.snu.ac.kr/login"):
        assert _codes(client, url, ["PAGE_BRAND_MISMATCH", "ASKS_ALL_SECRETS"]) == ("low", [])
