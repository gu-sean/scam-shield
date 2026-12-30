"""파일 검사 (/v1/check/file)와 MalwareBazaar 해시 조회."""

import httpx
import pytest

from app import services
from app.checks.files import FILE_SIGNALS
from app.detection.scoring import WEIGHTS
from app.lookups.malware_bazaar import MalwareBazaar

SHA = "a" * 64


def bazaar(answer, calls=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(request)
        return answer() if callable(answer) else answer

    return MalwareBazaar("test-key", httpx.Client(transport=httpx.MockTransport(handler)))


def check(client, kind="apk", signals=(), sha=SHA):
    r = client.post("/v1/check/file", json={"sha256": sha, "kind": kind, "signals": list(signals)})
    assert r.status_code == 200, r.text
    return r.json()


def test_every_signal_has_a_weight():
    assert set(FILE_SIGNALS) <= set(WEIGHTS)


@pytest.mark.parametrize(
    ("kind", "signals", "risk"),
    [
        ("image", [], "low"),
        ("pdf", [], "low"),
        ("exe", ["EXE_FILE"], "low"),
        ("office", ["OFFICE_MACRO"], "low"),
        ("office", ["OFFICE_REMOTE"], "caution"),
        ("pdf", ["PDF_ACTION"], "low"),
        ("archive", ["ARCHIVE_UNSEEN"], "low"),
        ("other", ["HTML_LOGIN"], "caution"),
        ("other", ["HTML_LOGIN", "HTML_HIDDEN", "DISGUISED_NAME"], "high"),
        ("apk", ["APK_FILE"], "caution"),
        ("script", ["SCRIPT_FILE"], "caution"),
        ("archive", ["ARCHIVE_RUNNABLE", "ENCRYPTED_ARCHIVE"], "caution"),
        ("apk", ["APK_FILE", "APK_READS_SMS", "APK_INSTALLS_APPS"], "high"),
        ("apk", ["APK_FILE", "DISGUISED_NAME"], "high"),
        ("exe", ["EXE_FILE", "TYPE_MISMATCH", "DISGUISED_NAME"], "high"),
    ],
)
def test_risk_by_signals(client, kind, signals, risk):
    body = check(client, kind, signals)
    assert body["risk"] == risk
    assert [r["code"] for r in body["reasons"]] == [c for c in FILE_SIGNALS if c in signals]
    assert body["hash_checked"] is False


def test_login_page_file_warns_about_passwords(client):
    body = check(client, "other", ["HTML_LOGIN"])
    assert "비밀번호" in body["summary"] and "비밀번호" in body["actions"][0]


def test_unseen_archive_is_not_called_clean(client):
    assert "확인하지 못했습니다" in check(client, "archive", ["ARCHIVE_UNSEEN"])["summary"]


def test_unknown_signals_are_ignored(client):
    assert check(client, "other", ["BLOCKLIST", "MALWARE_HASH", "zzz"])["score"] == 0


def test_known_malware_is_high(client):
    calls = []
    found = {"query_status": "ok", "data": [{"signature": "SpyNote"}]}
    services.malware_bazaar = bazaar(httpx.Response(200, json=found), calls)
    body = check(client, "archive")
    assert body["risk"] == "high" and "SpyNote" in body["reasons"][0]["message"] and body["hash_checked"]
    assert calls[0].headers["Auth-Key"] == "test-key"
    assert calls[0].content.decode() == f"query=get_info&hash={SHA}"
    check(client, "archive")
    assert len(calls) == 1  # 같은 파일은 캐시


def test_unknown_hash_and_failures_are_different(client):
    services.malware_bazaar = bazaar(httpx.Response(200, json={"query_status": "hash_not_found"}))
    assert check(client, "exe", ["EXE_FILE"])["hash_checked"] is True
    services.cache.clear()
    calls = []
    for bad in (
        httpx.Response(500),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json={"query_status": "no_api_key"}),
        httpx.Response(200, json=[]),
    ):
        services.malware_bazaar = bazaar(bad, calls)
        assert check(client, "exe", ["EXE_FILE"])["hash_checked"] is False
    assert len(calls) == 4  # 실패는 캐시하지 않음


def test_personal_files_are_not_looked_up(client):
    calls = []
    services.malware_bazaar = bazaar(httpx.Response(200, json={"query_status": "hash_not_found"}), calls)
    check(client, "image")
    check(client, "other")
    check(client, "apk", ["APK_FILE"], sha=None)
    assert not calls


def test_rejects_bad_input(client):
    assert client.post("/v1/check/file", json={"sha256": "xyz", "kind": "apk"}).status_code == 422
    assert client.post("/v1/check/file", json={"sha256": SHA, "kind": "movie"}).status_code == 422
