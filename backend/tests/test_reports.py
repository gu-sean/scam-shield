"""계좌·번호 신고와 오탐·미탐 신고."""

import hashlib

import pytest
from fastapi.testclient import TestClient

from app import services
from app.detection.masking import hash_identifier
from app.feedback import url_excerpt
from app.main import app
from app.stores.db import open_pool
from app.stores.reports import (
    REPORT_MIN_INSTALLS,
    FeedbackItem,
    MemoryReportStore,
    PostgresReportStore,
    network_hash,
    reporter_hash,
)

PHONE = "010-9876-5432"


def client_for(n: int, net: int | None = None) -> TestClient:
    """설치 n번. 기본으로 설치마다 다른 /24 네트워크(10.0.n.0/24)에서 접속함"""
    net = n if net is None else net
    return TestClient(app, headers={"X-Install-Id": f"test-install-{n:04d}"}, client=(f"10.0.{net}.5", 50000))


def report(c: TestClient, value: str = PHONE, kind: str = "phone"):
    return c.post("/v1/report/identifier", json={"kind": kind, "value_hash": hash_identifier(value)})


def check(c: TestClient, text: str, value: str = PHONE) -> dict:
    return c.post("/v1/check/text", json={"text": text, "identifier_hashes": [hash_identifier(value)]}).json()


def test_identifier_counts_only_after_distinct_installs():
    text = "이 번호로 연락 주세요"
    for n in range(REPORT_MIN_INSTALLS - 1):
        assert report(client_for(n)).status_code == 202
        report(client_for(n))  # 같은 설치가 여러 번 신고해도 한 표
    services.cache.clear()
    assert check(client_for(99), text)["reported_identifier"] is False

    report(client_for(REPORT_MIN_INSTALLS))
    services.cache.clear()
    body = check(client_for(99), text)
    assert body["reported_identifier"] is True and body["risk"] != "low"


def test_many_installs_from_one_network_count_once():
    """설치 ID는 지어낼 수 있으므로, 한 네트워크에서 온 신고는 설치가 몇 개든 한 곳으로 셈"""
    for n in range(REPORT_MIN_INSTALLS + 2):
        report(client_for(n, net=1))
    services.cache.clear()
    assert check(client_for(99), "이 번호로 연락 주세요")["reported_identifier"] is False


def test_network_hash_groups_by_prefix():
    assert network_hash("203.0.113.7") == network_hash("203.0.113.200")
    assert network_hash("203.0.113.7") != network_hash("203.0.114.7")
    assert network_hash("2001:db8:1:2::1") == network_hash("2001:db8:1:ffff::9")
    assert network_hash("2001:db8:1::1") != network_hash("2001:db8:2::1")
    assert "203.0.113" not in network_hash("203.0.113.7")


def test_memory_store_needs_distinct_installs_and_networks():
    store = MemoryReportStore()
    h = hash_identifier(PHONE)
    for r in ("r1", "r2", "r3"):
        store.report_identifier("phone", h, r, "same-net")
    assert not store.any_reported([h])  # 설치 3곳, 네트워크 1곳
    store.report_identifier("phone", h, "r1", "net-2")  # 이미 신고한 설치가 네트워크만 바꿔도 새 표가 아님
    store.report_identifier("phone", h, "r4", "net-2")
    assert not store.any_reported([h])  # 네트워크 2곳
    assert store.report_identifier("phone", h, "r5", "net-3") == 3
    assert store.any_reported([h])


def test_report_rejects_raw_numbers():
    r = client_for(1).post("/v1/report/identifier", json={"kind": "phone", "value_hash": "01098765432"})
    assert r.status_code == 422


def test_verified_identifier_counts_immediately():
    store = MemoryReportStore()
    store.verified.add(hash_identifier(PHONE))
    assert store.any_reported([hash_identifier(PHONE)])


def test_feedback_stores_masked_excerpt_once_per_install():
    c = client_for(7)
    payload = {"kind": "false_positive", "target": "text", "input": "엄마 나 010-1234-5678로 연락해"}
    assert c.post("/v1/feedback", json=payload).json() == {"received": True}
    assert c.post("/v1/feedback", json=payload).json() == {"received": False}
    assert client_for(8).post("/v1/feedback", json=payload).json() == {"received": True}
    item = services.reports.feedback[0]
    assert "1234-5678" not in item.masked_excerpt and item.masked_excerpt.startswith("엄마 나 010-")
    assert item.reporter == reporter_hash("test-install-0007") and "test-install" not in item.reporter


def test_url_feedback_keeps_host_only():
    assert url_excerpt("https://evil.example.com/login?token=abc") == "https://evil.example.com"
    assert url_excerpt("evil.example.com/x") == "http://evil.example.com"
    c = client_for(9)
    c.post("/v1/feedback", json={"kind": "false_negative", "target": "url", "input": "https://a.example/p?q=1"})
    assert services.reports.feedback[0].masked_excerpt == "https://a.example"


# --- Postgres (docker compose up -d db 가 떠 있을 때만) ------------------------------


@pytest.fixture
def pg_reports():
    pool = open_pool("postgresql://scam:scam@localhost:5432/scam_shield", "pytest", timeout=2.0)
    if pool is None:
        pytest.skip("로컬 Postgres가 없어 건너뜀 (docker compose up -d db)")
    value_hash = hashlib.sha256(b"pytest-identifier").hexdigest()

    def cleanup():
        with pool.connection() as conn:
            conn.execute("DELETE FROM reported_identifier_vote WHERE value_hash = %s", (value_hash,))
            conn.execute("DELETE FROM reported_identifier WHERE value_hash = %s", (value_hash,))
            conn.execute("DELETE FROM feedback WHERE input_hash = 'pytest-input'")

    cleanup()
    yield PostgresReportStore(pool), value_hash
    cleanup()
    pool.close()


def test_postgres_report_store(pg_reports):
    store, value_hash = pg_reports
    assert store.report_identifier("phone", value_hash, "r1", "n1") == 1
    assert store.report_identifier("phone", value_hash, "r1", "n1") == 1
    assert store.report_identifier("phone", value_hash, "r2", "n1") == 1  # 같은 네트워크
    assert store.report_identifier("phone", value_hash, "r3", "n1") == 1
    assert not store.any_reported([value_hash])
    store.report_identifier("phone", value_hash, "r4", "n2")
    assert store.report_identifier("phone", value_hash, "r5", "n3") == 3
    assert store.any_reported([value_hash])

    item = FeedbackItem("pytest-input", "false_positive", "text", "마스킹된 앞부분", "r1")
    assert store.add_feedback(item) is True
    assert store.add_feedback(item) is False


def test_cached_result_refreshes_when_identifier_becomes_reported():
    text = "이 번호로 연락 주세요"
    assert check(client_for(99), text)["reported_identifier"] is False  # 캐시에 들어감
    for n in range(REPORT_MIN_INSTALLS):
        report(client_for(n))
    assert check(client_for(99), text)["reported_identifier"] is True  # 캐시를 비우지 않아도 반영


def test_prune_reports_respects_retention(pg_reports):
    from app.stores.reports import PENDING_FEEDBACK_DAYS, VOTE_DAYS, prune_reports

    store, value_hash = pg_reports
    for r in ("r1", "r2", "r3"):
        store.report_identifier("phone", value_hash, r, f"net-{r}")
    store.add_feedback(FeedbackItem("pytest-input", "false_positive", "text", "x", "r1"))
    with store.pool.connection() as conn:
        conn.execute(
            "UPDATE reported_identifier_vote SET created_at = now() - make_interval(days => %s) "
            "WHERE value_hash = %s AND reporter_hash = 'r1'",
            (VOTE_DAYS + 1, value_hash),
        )
        conn.execute(
            "UPDATE feedback SET created_at = now() - make_interval(days => %s) WHERE input_hash = 'pytest-input'",
            (PENDING_FEEDBACK_DAYS + 1,),
        )
    removed = prune_reports(store.pool)
    assert removed["votes"] >= 1 and removed["feedback"] >= 1
    assert not store.any_reported([value_hash])  # 3표 → 2표
    assert store.add_feedback(FeedbackItem("pytest-input", "false_positive", "text", "x", "r1")) is True
