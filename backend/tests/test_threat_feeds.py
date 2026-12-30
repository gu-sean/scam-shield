import json
from pathlib import Path

import httpx
import pytest

from app import services
from app.lookups.feeds import parse_urlhaus_csv
from app.lookups.safe_browsing import ATTRIBUTION, SafeBrowsingClient
from app.stores.blocklist import (
    Entry,
    MemoryBlocklistStore,
    PostgresBlocklistStore,
    host_hash,
    is_host_blockable,
    normalize_url,
    open_postgres_store,
)

FIXTURE = Path(__file__).parent / "fixtures" / "urlhaus_recent.csv"


# --- URL 정규화와 호스트 단위 차단 규칙 -------------------------------------------------


def test_normalize_url_ignores_case_default_port_and_fragment():
    assert normalize_url("HTTPS://Evil.Example.com:443/Path?a=1#x") == "https://evil.example.com/Path?a=1"
    assert normalize_url("evil.example.com") == "http://evil.example.com/"
    assert normalize_url("http://1.2.3.4:8080/x") == "http://1.2.3.4:8080/x"
    assert normalize_url("http://a.com:99999/") == "http://a.com/"  # 범위를 넘는 포트에도 예외가 나지 않음


@pytest.mark.parametrize(
    ("host", "blockable"),
    [
        ("free-gift-claim.example.net", True),
        ("198.51.100.7", True),
        ("raw.githubusercontent.com", False),  # 공유 호스트
        ("docs.google.com", False),
        ("someone.tistory.com", False),  # 공유 호스트의 하위 도메인
        ("blog.naver.com", False),
        ("m.naver.com", False),  # 공식 브랜드 도메인
    ],
)
def test_host_level_blocking_skips_shared_and_official_hosts(host, blockable):
    assert is_host_blockable(host) is blockable


# --- URLhaus 파싱 ----------------------------------------------------------------------


def test_parse_urlhaus_keeps_online_urls_only():
    urls = [e.url for e in parse_urlhaus_csv(FIXTURE.read_text(encoding="utf-8"))]
    assert "http://198.51.100.7:8080/bins/x86" in urls
    assert "https://free-gift-claim.example.net/setup.exe" in urls
    assert "https://dead-host.example.org/a.zip" not in urls
    assert len(urls) == 4


def test_parse_urlhaus_without_header_uses_default_columns():
    line = '"1","2026-12-05 10:00:00","http://bad.example/x","online","","malware_download","","",""'
    assert [e.url for e in parse_urlhaus_csv(line)] == ["http://bad.example/x"]


# --- 메모리 저장소 매칭 ------------------------------------------------------------------


def test_memory_store_matches_dedicated_host_but_not_shared_host():
    store = MemoryBlocklistStore()
    store.upsert(parse_urlhaus_csv(FIXTURE.read_text(encoding="utf-8")))

    assert store.match("https://free-gift-claim.example.net/other-page") == "urlhaus"  # 같은 전용 호스트
    assert store.match("https://raw.githubusercontent.com/evil/repo/main/payload.ps1") == "urlhaus"  # URL 일치
    assert store.match("https://raw.githubusercontent.com/good/repo/main/README.md") is None
    assert store.match("https://blog.naver.com/another-user/1") is None
    assert host_hash("free-gift-claim.example.net")[:8] in store.host_prefixes()
    assert host_hash("raw.githubusercontent.com")[:8] not in store.host_prefixes()


# --- Safe Browsing 클라이언트 ------------------------------------------------------------


def sb_client(handler) -> SafeBrowsingClient:
    return SafeBrowsingClient("test-key", http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_safe_browsing_sends_documented_request_and_parses_matches():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["key"] = request.url.params["key"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "matches": [
                    {
                        "threatType": "SOCIAL_ENGINEERING",
                        "platformType": "ANY_PLATFORM",
                        "threatEntryType": "URL",
                        "threat": {"url": "http://phish.example/login"},
                        "cacheDuration": "300.000s",
                    }
                ]
            },
        )

    found = sb_client(handler).lookup(["http://phish.example/login", "https://ok.example"])

    assert seen["key"] == "test-key"
    info = seen["body"]["threatInfo"]
    assert "SOCIAL_ENGINEERING" in info["threatTypes"]
    assert info["threatEntries"] == [{"url": "http://phish.example/login"}, {"url": "https://ok.example"}]
    assert set(found) == {"http://phish.example/login"}
    assert found["http://phish.example/login"].cache_seconds == 300.0
    assert "피싱" in found["http://phish.example/login"].message


def test_safe_browsing_empty_object_means_no_match():
    assert sb_client(lambda r: httpx.Response(200, json={})).lookup(["https://ok.example"]) == {}


def test_safe_browsing_errors_fail_open():
    assert sb_client(lambda r: httpx.Response(403, json={"error": {}})).lookup(["https://x.example"]) == {}


# --- API에 연결된 동작 -------------------------------------------------------------------


def phishing_sb(url: str, cache: str = "300s") -> SafeBrowsingClient:
    return sb_client(
        lambda r: httpx.Response(
            200,
            json={"matches": [{"threatType": "SOCIAL_ENGINEERING", "threat": {"url": url}, "cacheDuration": cache}]},
        )
    )


def test_check_url_safe_browsing_match_is_high_with_google_attribution(client):
    services.safe_browsing = phishing_sb("https://login-verify.example/account")
    body = client.post("/v1/check/url", json={"url": "https://login-verify.example/account"}).json()

    assert body["risk"] == "high"
    assert any(r["code"] == "SAFE_BROWSING" for r in body["reasons"])
    assert body["attribution"] == [ATTRIBUTION]
    assert body["advisory_url"].startswith("https://developers.google.com/safe-browsing")
    assert body["learn_more_url"] == "https://www.antiphishing.org"


def test_safe_browsing_result_is_not_cached_past_cache_duration(client):
    services.safe_browsing = phishing_sb("https://login-verify.example/a", cache="0s")
    client.post("/v1/check/url", json={"url": "https://login-verify.example/a"})
    # cacheDuration 0초 → 다음 요청은 캐시가 아니라 새로 조회해야 함
    assert client.post("/v1/check/url", json={"url": "https://login-verify.example/a"}).json()["cached"] is False


def test_non_google_warning_has_no_google_attribution(client):
    services.blocklist.upsert([Entry(url="http://198.51.100.7:8080/bins/x86", source="urlhaus")])
    body = client.post("/v1/check/url", json={"url": "http://198.51.100.7:8080/bins/x86"}).json()
    assert body["risk"] == "high"
    assert body["attribution"] == []


def test_check_text_finds_blocklisted_link_in_message(client):
    services.blocklist.upsert([Entry(url="https://free-gift-claim.example.net/setup.exe", source="urlhaus")])
    text = "택배 주소 불일치로 배송이 보류되었습니다. 확인: https://free-gift-claim.example.net/setup.exe"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] == "high"
    assert body["scam_type"] == "phishing"


def test_blocklist_prefixes_endpoint(client):
    services.blocklist.upsert([Entry(url="https://free-gift-claim.example.net/setup.exe", source="urlhaus")])
    body = client.get("/v1/blocklist/prefixes").json()
    assert body["prefix_hex_len"] == 8
    assert body["prefixes"] == [host_hash("free-gift-claim.example.net")[:8]]


def test_blocklist_prefixes_reuses_list_for_ten_minutes(client):
    """설치마다 하루 한 번 받아 가므로 DB를 매번 훑지 않음. 목록 갱신은 하루 한 번이라 10분 늦어도 됨"""
    services.blocklist.upsert([Entry(url="https://first.example.net/a", source="urlhaus")])
    first = client.get("/v1/blocklist/prefixes").json()
    services.blocklist.upsert([Entry(url="https://second.example.net/a", source="urlhaus")])
    assert client.get("/v1/blocklist/prefixes").json() == first
    services.cache.clear()
    assert client.get("/v1/blocklist/prefixes").json()["count"] == 2


# --- Postgres 저장소 (docker compose up -d db 가 떠 있을 때만) ------------------------------


@pytest.fixture
def pg_store():
    store = open_postgres_store("postgresql://scam:scam@localhost:5432/scam_shield", timeout=2.0)
    if store is None:
        pytest.skip("로컬 Postgres가 없어 건너뜀 (docker compose up -d db)")
    with store.pool.connection() as conn:
        conn.execute("DELETE FROM blocklist_url WHERE domain LIKE '%%.pytest.invalid'")
    yield store
    with store.pool.connection() as conn:
        conn.execute("DELETE FROM blocklist_url WHERE domain LIKE '%%.pytest.invalid'")
    store.pool.close()


def test_postgres_store_upsert_match_prefixes_and_prune(pg_store: PostgresBlocklistStore):
    entries = [
        Entry(url="https://bad-one.pytest.invalid/x", source="urlhaus"),
        Entry(url="https://bad-one.pytest.invalid/x", source="urlhaus"),  # 중복은 last_seen만 갱신
        Entry(url="https://manual.pytest.invalid/", source="manual"),
    ]
    pg_store.upsert(entries)

    assert pg_store.match("https://bad-one.pytest.invalid/another") == "urlhaus"
    assert pg_store.match("https://good.pytest.invalid/") is None
    assert host_hash("bad-one.pytest.invalid")[:8] in pg_store.host_prefixes()

    with pg_store.pool.connection() as conn:
        conn.execute(
            "UPDATE blocklist_url SET last_seen = now() - interval '40 days' WHERE domain LIKE '%%.pytest.invalid'"
        )
    pg_store.prune(30)
    assert pg_store.match("https://bad-one.pytest.invalid/x") is None  # 피드 항목은 삭제
    assert pg_store.match("https://manual.pytest.invalid/") == "manual"  # 수동 등록은 유지


def _recording_sb(sent: list[str]) -> SafeBrowsingClient:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.extend(e["url"] for e in json.loads(request.content)["threatInfo"]["threatEntries"])
        url = "https://login-verify.example/account"
        return httpx.Response(
            200,
            json={"matches": [{"threatType": "SOCIAL_ENGINEERING", "threat": {"url": url}, "cacheDuration": "300s"}]},
        )

    return sb_client(handler)


def test_url_fragment_is_never_sent_to_safe_browsing(client):
    sent: list[str] = []
    services.safe_browsing = _recording_sb(sent)
    body = client.post("/v1/check/url", json={"url": "https://login-verify.example/account#access_token=secret"}).json()
    assert body["risk"] == "high"
    text = client.post(
        "/v1/check/text", json={"text": "확인 https://login-verify.example/account#access_token=secret2"}
    ).json()
    assert text["risk"] == "high" and text["attribution"] == [ATTRIBUTION]  # 원래 링크와 다시 이어 붙은 꼴
    assert sent and all("#" not in u and "secret" not in u for u in sent)


def test_safe_browsing_failure_does_not_log_the_api_key(caplog):
    http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(403)))
    assert SafeBrowsingClient("SECRET-KEY", http).lookup(["http://a.com/"]) == {}
    assert "403" in caplog.text and "SECRET-KEY" not in caplog.text
