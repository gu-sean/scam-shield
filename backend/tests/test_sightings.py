"""여러 사용자의 검사 결과 합치기 (번호·계좌 7일 집계)"""

import pytest
from fastapi.testclient import TestClient

from app import services
from app.detection.masking import hash_identifier
from app.main import app
from app.stores.db import open_pool
from app.stores.sightings import (
    SIGHTING_DAYS,
    SIGHTING_MIN,
    Checker,
    MemorySightingStore,
    PostgresSightingStore,
    SightingKeys,
    prune_sightings,
)

PHONE = hash_identifier("010-9876-5432")
SCAM = "엄마 나 폰 액정 깨져서 이 번호로 연락해 급하게 80만원만 보내줘"
PLAIN = "이 번호로 연락 주세요"
SIGNAL = "최근 여러 사람의 의심 메시지에 나온 번호·계좌"


def check(n: int, text: str, net: int | None = None, **extra) -> dict:
    net = n if net is None else net
    c = TestClient(app, headers={"X-Install-Id": f"test-install-{n:04d}"}, client=(f"10.0.{net}.5", 50000))
    return c.post("/v1/check/text", json={"text": text, "identifier_hashes": [PHONE], **extra}).json()


def test_number_seen_in_risky_messages_of_several_people():
    for n in range(SIGHTING_MIN):
        assert SIGNAL not in check(n, PLAIN)["signals"]
        assert check(n, SCAM)["risk"] == "high"  # 두 번째부터는 캐시된 판정이지만 그래도 셈
    body = check(99, PLAIN)
    assert SIGNAL in body["signals"] and body["score"] == 30  # 새 번호 안내 10 + 집계 20
    assert body["risk"] == "low"  # 이 신호만으로는 경고하지 않음
    assert "의심 메시지" in body["summary"]


def test_same_person_or_network_counts_once():
    for _ in range(SIGHTING_MIN):
        check(1, SCAM)
    for n in range(SIGHTING_MIN + 1):
        check(n, SCAM, net=1)
    assert SIGNAL not in check(99, PLAIN)["signals"]


def test_harmless_messages_do_not_count():
    for n in range(SIGHTING_MIN + 1):
        check(n, PLAIN)
    assert not services.sightings.rows


def test_reported_number_alone_does_not_feed_itself():
    services.reports.verified.add(PHONE)
    assert check(1, PLAIN)["risk"] == "caution"  # 신고 이력 때문에 '주의'
    assert not services.sightings.rows


def test_client_llm_verdict_does_not_count():
    check(1, SCAM, llm_verdict={"verdict": "scam", "reason": "x"})
    assert not services.sightings.rows


def test_expires_after_a_week():
    now = [1_000_000.0]
    store = MemorySightingStore(now=lambda: now[0])
    for n in range(SIGHTING_MIN):
        store.record([PHONE], Checker(f"r{n}", f"n{n}"))
    assert store.any_seen([PHONE])
    now[0] += SIGHTING_DAYS * 86_400 + 1
    assert not store.any_seen([PHONE])


def test_stored_values_cannot_be_linked():
    keys = SightingKeys("secret")
    who = Checker("r1", "n1")
    a, b = keys.row(PHONE, who), keys.row(hash_identifier("010-1111-2222"), who)
    assert PHONE not in (a.value_key, a.reporter_key, a.network_key)
    assert a.reporter_key != b.reporter_key and a.network_key != b.network_key  # 같은 사람의 검사를 이을 수 없음
    assert SightingKeys("other").value(PHONE) != a.value_key


class BrokenPool:
    def connection(self):
        import psycopg

        raise psycopg.OperationalError("down")


def test_database_trouble_does_not_break_checks():
    services.sightings = PostgresSightingStore(BrokenPool(), SightingKeys("s"))
    assert check(1, SCAM)["risk"] == "high"


def test_postgres_store():
    pool = open_pool("postgresql://scam:scam@localhost:5432/scam_shield", "pytest", timeout=2.0)
    if pool is None:
        pytest.skip("로컬 Postgres가 없어 건너뜀 (docker compose up -d db)")
    store = PostgresSightingStore(pool, SightingKeys("pytest"))
    key = store.keys.value(PHONE)
    try:
        for r, n in (("r1", "n1"), ("r1", "n1"), ("r2", "n1"), ("r3", "n1")):
            store.record([PHONE], Checker(r, n))
        assert not store.any_seen([PHONE])  # 네트워크 한 곳
        store.record([PHONE], Checker("r4", "n2"))
        store.record([PHONE], Checker("r5", "n3"))
        assert store.any_seen([PHONE])
        with pool.connection() as conn:
            conn.execute(
                "UPDATE identifier_sighting SET seen_at = now() - make_interval(days => %s) WHERE value_key = %s",
                (SIGHTING_DAYS + 1, key),
            )
        assert not store.any_seen([PHONE])
        assert prune_sightings(pool) >= 5
    finally:
        with pool.connection() as conn:
            conn.execute("DELETE FROM identifier_sighting WHERE value_key = %s", (key,))
        pool.close()
