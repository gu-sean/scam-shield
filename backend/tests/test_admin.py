"""운영자 도구 (로컬 Postgres가 떠 있을 때만)"""

import pytest

from app.detection.masking import hash_identifier
from app.jobs import admin
from app.jobs.evaluate import load
from app.stores.blocklist import PostgresBlocklistStore
from app.stores.db import open_pool
from app.stores.reports import FeedbackItem, PostgresReportStore

NUMBER = "010-0000-1111"
URL = "https://admin-test.pytest.invalid/login"


@pytest.fixture
def pool():
    p = open_pool("postgresql://scam:scam@localhost:5432/scam_shield", "pytest-admin", timeout=2.0)
    if p is None:
        pytest.skip("로컬 Postgres가 없어 건너뜀 (docker compose up -d db)")

    def cleanup():
        with p.connection() as conn:
            conn.execute("DELETE FROM feedback WHERE input_hash LIKE 'pytest-admin%%'")
            conn.execute("DELETE FROM reported_identifier WHERE value_hash = %s", (hash_identifier(NUMBER),))
            conn.execute("DELETE FROM blocklist_url WHERE domain = 'admin-test.pytest.invalid'")

    cleanup()
    yield p
    cleanup()
    p.close()


def _feedback(pool, suffix: str, kind: str, text: str) -> int:
    PostgresReportStore(pool).add_feedback(FeedbackItem(f"pytest-admin-{suffix}", kind, "text", text, "r"))
    with pool.connection() as conn:
        return conn.execute("SELECT id FROM feedback WHERE input_hash = %s", (f"pytest-admin-{suffix}",)).fetchone()[0]


def test_review_feedback_appends_to_eval_file(pool, tmp_path):
    out = tmp_path / "reported.tsv"
    fn = _feedback(pool, "fn", "false_negative", "카톡 아이디로\t연락주세요 선입금만 받아요")
    fp = _feedback(pool, "fp", "false_positive", "엄마 나 오늘 늦어")
    rej = _feedback(pool, "rej", "false_positive", "아무 말")

    assert any(f.id == fn for f in admin.list_feedback(pool))
    with pytest.raises(ValueError, match="--label"):
        admin.review_feedback(pool, fn, accept=True, out=out)
    admin.review_feedback(pool, fn, accept=True, label="secondhand", out=out)
    admin.review_feedback(pool, fp, accept=True, out=out)
    admin.review_feedback(pool, fp, accept=True, out=out)  # 같은 문장은 한 번만
    admin.review_feedback(pool, rej, accept=False, out=out)

    examples = load(out)
    assert [(e.label, e.text) for e in examples] == [
        ("secondhand", "카톡 아이디로 연락주세요 선입금만 받아요"),
        ("normal", "엄마 나 오늘 늦어"),
    ]
    assert all(f.id not in (fn, fp, rej) for f in admin.list_feedback(pool))
    assert any(f.id == rej for f in admin.list_feedback(pool, "rejected"))


def test_verify_identifier_counts_without_reports(pool):
    store = PostgresReportStore(pool)
    h = admin.verify_identifier(pool, "phone", NUMBER)
    assert h == hash_identifier(NUMBER) and store.any_reported([h])
    admin.verify_identifier(pool, "phone", NUMBER, verified=False)
    assert not store.any_reported([h])


def test_blocklist_add_and_remove(pool):
    store = PostgresBlocklistStore(pool)
    admin.blocklist_add(pool, URL)
    assert store.match(URL) == "manual"
    assert admin.blocklist_remove(pool, URL) == 1
    assert store.match(URL) is None


def test_stats_runs(pool):
    result = admin.stats(pool)
    assert set(result) == {"블랙리스트 (출처별)", "신고 (상태·종류별)", "번호 신고", "사례"}
