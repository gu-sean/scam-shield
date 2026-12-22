"""자체 분류 모델 단계: 파이프라인 연결은 가짜 모델로, 실제 모델 파일은 있을 때만 확인한다."""

import pytest

from app import services
from app.classifier import (
    CLASSIFIER_THRESHOLD,
    CLASSIFIER_WIDE_THRESHOLD,
    MODEL_DIR,
    SPAM_THRESHOLD,
    Analysis,
    ScamClassifier,
    load_classifier,
)
from app.llm import LlmVerdict

GRAY_FAMILY = "이모 나 지금 급한 일 생겨서 그런데 오늘만 50만원 빌려줄 수 있어? 내일 바로 갚을게"
GRAY_LINK = "[관리사무소] 소방 점검 예약 apt-check.click"


class FakeClassifier:
    def __init__(self, p: float) -> None:
        self.p = p
        self.calls: list[str] = []

    def scam_probability(self, masked_text: str) -> float:
        self.calls.append(masked_text)
        return self.p


def _check(client, text, **extra):
    res = client.post("/v1/check/text", json={"text": text, **extra})
    assert res.status_code == 200, res.text
    return res.json()


class BrokenClassifier:
    def scam_probability(self, masked_text: str) -> float:
        raise RuntimeError("onnx")


def test_busy_model_falls_back_to_rules_and_is_not_cached(client, monkeypatch):
    from app import pipeline

    monkeypatch.setattr(pipeline, "MODEL_WAIT_SECONDS", 0.01)
    services.classifier = FakeClassifier(0.99)
    assert pipeline._model_slot.acquire(timeout=1)  # 다른 요청이 모델을 쓰는 중
    try:
        busy = _check(client, GRAY_FAMILY)
    finally:
        pipeline._model_slot.release()
    assert busy["risk"] == "caution" and "자체 AI 모델: 사기 문장과 비슷함" not in busy["signals"]
    # 한가해지면 같은 글도 다시 모델까지 본다 (바빴던 결과를 캐시하지 않음)
    assert _check(client, GRAY_FAMILY)["risk"] == "high"


def test_model_error_does_not_fail_check(client):
    services.classifier = BrokenClassifier()
    assert _check(client, GRAY_FAMILY)["risk"] == "caution"


def test_model_raises_gray_message_without_llm(client):
    services.classifier = FakeClassifier(0.99)
    data = _check(client, GRAY_FAMILY)
    assert data["risk"] == "high"
    assert "자체 AI 모델: 사기 문장과 비슷함" in data["signals"]
    # 사용자 키가 있으면 더 나은 LLM 판정을 받을 수 있게 질문은 그대로 준다
    assert data["llm_request"] is not None


def test_model_lifts_zero_score_link_only_to_caution(client):
    services.classifier = FakeClassifier(0.99)
    assert _check(client, GRAY_LINK)["risk"] == "caution"


def test_low_probability_changes_nothing(client):
    services.classifier = FakeClassifier(CLASSIFIER_THRESHOLD - 0.01)
    assert _check(client, GRAY_FAMILY)["risk"] == "caution"


def test_model_never_lowers(client):
    services.classifier = FakeClassifier(0.0)
    assert _check(client, GRAY_FAMILY)["risk"] == "caution"


def test_llm_verdict_wins_over_model(client):
    fake = FakeClassifier(0.99)
    services.classifier = fake
    data = _check(client, GRAY_FAMILY, llm_verdict={"verdict": "normal", "reason": "가족 대화"})
    assert data["risk"] == "low" and fake.calls == []
    services.llm_judge = type("J", (), {"judge": lambda self, *a: LlmVerdict(False, "정상")})()
    assert _check(client, GRAY_FAMILY)["risk"] == "low"


PLAIN = "내일 회의 3시에 해요"


def test_zero_score_message_skips_model_by_default(client):
    fake = FakeClassifier(0.99)
    services.classifier = fake
    assert _check(client, PLAIN)["risk"] == "low"
    assert fake.calls == []


@pytest.fixture
def wide():
    services.classifier_wide = True


def test_zero_score_message_flagged_only_above_wide_threshold(client, wide):
    services.classifier = FakeClassifier(CLASSIFIER_WIDE_THRESHOLD - 0.01)
    data = _check(client, PLAIN)
    assert data["risk"] == "low" and data["llm_request"] is None


def test_model_flags_zero_score_message_to_caution_and_asks_user_llm(client, wide):
    # 규칙이 못 본 바꿔 쓴 사기("차액 돌려주셔야 해요")를 모델이 강하게 사기로 보면 '주의'까지만, 사용자 LLM에도 묻는다
    services.classifier = FakeClassifier(0.99)
    data = _check(client, PLAIN)
    assert data["risk"] == "caution"
    assert "자체 AI 모델: 사기 문장과 비슷함" in data["signals"]
    assert data["llm_request"] is not None


def test_user_llm_overrules_model_on_zero_score_message(client, wide):
    services.classifier = FakeClassifier(0.99)
    assert _check(client, PLAIN, llm_verdict={"verdict": "normal", "reason": "회의 일정"})["risk"] == "low"
    assert _check(client, PLAIN, llm_verdict={"verdict": "scam", "reason": "사기"})["risk"] == "caution"


def test_model_sees_masked_text_only(client):
    fake = FakeClassifier(0.0)
    services.classifier = fake
    _check(client, GRAY_FAMILY + " 010-1234-5678")
    assert fake.calls and all("1234-5678" not in c for c in fake.calls)


@pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(), reason="모델 파일 없음 (ml/train_classifier.py --export)")
def test_real_model_separates_obvious_cases():
    clf = load_classifier()
    assert clf is not None
    scam = clf.scam_probability("엄마 나 폰 액정 깨져서 이 번호로 연락해 급하게 80만원만 보내줘")
    normal = clf.scam_probability("내일 저녁 7시에 집 앞 식당에서 보자 늦으면 연락할게")
    assert scam > 0.8 > 0.2 > normal


@pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(), reason="모델 파일 없음 (ml/train_classifier.py --export)")
def test_real_model_finds_scam_at_end_of_long_conversation():
    clf = load_classifier()
    assert clf is not None
    chat = ["내일 저녁 7시에 집 앞 식당에서 보자 늦으면 연락할게", "네 알겠어요 그때 봬요"] * 8
    scam = "엄마 나 폰 액정 깨져서 이 번호로 연락해 급하게 80만원만 보내줘"
    windows = clf.windows("\n".join([*chat, scam]))
    assert len(windows) > 1 and scam in windows[-1]
    assert all(len(clf.tokenizer.encode(w).ids) <= 128 for w in windows)
    assert clf.scam_probability("\n".join([*chat, scam])) > 0.8
    assert clf.scam_probability("\n".join(chat)) < 0.2
    assert clf.windows("짧은 한 줄") == ["짧은 한 줄"]


class ThreeWayClassifier:
    """3갈래 모델 흉내: 사기·스팸 확률과 '비슷한 사기 문장'을 돌려준다"""

    def __init__(self, scam: float, spam: float, examples: list[str] | None = None) -> None:
        self.scam, self.spam, self.examples = scam, spam, examples or []
        self.runs = 0

    def analyze(self, masked_text: str) -> Analysis:
        self.runs += 1
        return Analysis(self.scam, self.spam, spam_top=self.spam > self.scam)

    def scam_probability(self, masked_text: str) -> float:
        return self.analyze(masked_text).scam

    def similar(self, analysis: Analysis, k: int = 3) -> list[str]:
        return self.examples[:k]


GAMBLING_AD = "신규 가입 첫충 20% 매충 10% 먹튀 없는 안전 놀이터 카톡 문의"


def test_spam_like_message_gets_spam_notice_without_raising_risk(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.05, spam=0.97)
    data = _check(client, GAMBLING_AD)
    assert data["risk"] == "low"
    assert "자체 AI 모델: 광고·스팸 문자와 비슷함" in data["signals"]
    assert "스팸" in data["summary"] and any("118" in a for a in data["actions"])


def test_spam_notice_needs_high_spam_probability(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.05, spam=SPAM_THRESHOLD - 0.01)
    assert "자체 AI 모델: 광고·스팸 문자와 비슷함" not in _check(client, GAMBLING_AD)["signals"]


def test_scam_verdict_wins_over_spam(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.99, spam=0.95)
    data = _check(client, GAMBLING_AD)
    assert data["risk"] != "low" and "자체 AI 모델: 광고·스팸 문자와 비슷함" not in data["signals"]


def test_similar_examples_go_into_user_llm_prompt(client):
    services.classifier = ThreeWayClassifier(scam=0.5, spam=0.0, examples=["예시 사기 문장 하나"])
    data = _check(client, GRAY_FAMILY)
    assert data["llm_request"] is not None
    assert "말투가 비슷한 사기 메시지 예시" in data["llm_request"]["prompt"]
    assert "예시 사기 문장 하나" in data["llm_request"]["prompt"]
    assert (
        services.classifier.runs == 1
    )  # 예시와 판정이 모델 한 번을 같이 쓴다 (가짜 모델은 캐시가 없어 호출 수로 확인)


def test_first_contact_message_gets_follow_up_guidance(client):
    data = _check(client, "안녕하세요 혹시 김민지님 맞으신가요? 번호가 저장돼 있어서요")
    assert data["risk"] == "low"
    assert any("다시 검사" in a for a in data["actions"])


def test_plain_message_keeps_default_guidance(client):
    assert not any("다시 검사" in a for a in _check(client, PLAIN)["actions"])


@pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(), reason="모델 파일 없음")
def test_old_two_way_model_still_loads_without_config(tmp_path):
    import shutil

    for f in ("model.onnx", "tokenizer.json"):
        shutil.copy(MODEL_DIR / f, tmp_path / f)
    clf = ScamClassifier(tmp_path)
    a = clf.analyze("엄마 나 폰 액정 깨져서 이 번호로 연락해 급하게 80만원만 보내줘")
    assert a.scam > 0.8 and a.spam == 0.0 and a.vector is None and clf.similar(a) == []
