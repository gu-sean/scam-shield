"""자체 분류 모델 단계: 파이프라인 연결은 가짜 모델로, 실제 모델 파일은 있을 때만 확인함"""

import pytest

from app import services
from app.ai.classifier import (
    CLASSIFIER_THRESHOLD,
    CLASSIFIER_WIDE_THRESHOLD,
    MODEL_DIR,
    SPAM_THRESHOLD,
    Analysis,
    ScamClassifier,
    is_reply,
    load_classifier,
)
from app.ai.llm import LlmVerdict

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


def test_model_agreement_raises_strong_phrase_to_high(client):
    """확실한 문구(40점)에 자체 모델까지 사기로 보면 '높음', 모델이 아니라고 하면 '주의' 그대로."""
    text = "불러 드리는 안전계좌로 돈을 옮겨 주세요"
    services.classifier = FakeClassifier(0.1)
    assert _check(client, text)["risk"] == "caution"
    services.cache.clear()
    services.classifier = FakeClassifier(0.99)
    assert _check(client, text)["risk"] == "high"


def test_busy_model_falls_back_to_rules_and_is_not_cached(client, monkeypatch):
    from app.checks import model as model_check

    monkeypatch.setattr(model_check, "MODEL_WAIT_SECONDS", 0.01)
    services.classifier = FakeClassifier(0.99)
    assert model_check._model_slot.acquire(timeout=1)  # 다른 요청이 모델을 쓰는 중
    try:
        busy = _check(client, GRAY_FAMILY)
    finally:
        model_check._model_slot.release()
    assert busy["risk"] == "caution" and "자체 AI 모델: 사기 문장과 비슷함" not in busy["signals"]
    # 한가해지면 같은 글도 다시 모델까지 봄 (바빴던 결과를 캐시하지 않음)
    assert _check(client, GRAY_FAMILY)["risk"] == "high"


def test_model_error_does_not_fail_check(client):
    services.classifier = BrokenClassifier()
    assert _check(client, GRAY_FAMILY)["risk"] == "caution"


def test_model_raises_gray_message_without_llm(client):
    services.classifier = FakeClassifier(0.99)
    data = _check(client, GRAY_FAMILY)
    assert data["risk"] == "high"
    assert "자체 AI 모델: 사기 문장과 비슷함" in data["signals"]
    # 사용자 키가 있으면 더 나은 LLM 판정을 받을 수 있게 질문은 그대로 줌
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
    # 규칙이 못 본 바꿔 쓴 사기("차액 돌려주셔야 해요")를 모델이 강하게 사기로 보면 '주의'까지만, 사용자 LLM에도 물음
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


def test_reply_lines_are_found_even_after_masking():
    from app.detection.masking import mask_text

    # 번호 가리기가 NFKC로 'ㅋ'를 다른 자모로 바꿔도 대답 줄로 알아봄
    for line in ("네", "ㅋㅋㅋ", "ㅇㅋ", "아 그래요?", "헐 진짜?", "음.."):
        assert is_reply(line) and is_reply(mask_text(line)), line
    for line in ("네 계좌로 보내 주세요", "엄마", "바빠?", "문자해줘"):
        assert not is_reply(line), line


@pytest.mark.skipif(not (MODEL_DIR / "model.onnx").exists(), reason="모델 파일 없음 (ml/train_classifier.py --export)")
def test_chat_joins_short_pieces_and_keeps_messages_apart():
    clf = load_classifier()
    assert clf is not None
    split_scam = "엄마 나 폰 액정 깨졌어\n응?\n이 번호로 연락해\nㅇㅋ\n급하게 80만원만 보내줘"
    assert clf.windows(split_scam) == ["엄마 나 폰 액정 깨졌어 이 번호로 연락해 급하게 80만원만 보내줘"]
    long_a = "예약하신 펜션 체크인은 오후 3시부터이고 주차는 건물 뒤편에 하시면 됩니다"
    long_b = "이번 달 법인카드 사용 내역은 금요일까지 경영지원팀에 제출해 주세요"
    assert clf.windows(f"{long_a}\n네\n{long_b}") == [long_a, long_b]
    # 대답 줄이 없는 여러 줄 문자 한 통은 통째로 봄
    sms = "[국외발신]\n고객님 택배 주소가 틀렸습니다\n아래에서 고쳐 주세요"
    assert clf.windows(sms) == [sms]


class ThreeWayClassifier:
    """3갈래 모델 흉내: 사기·스팸 확률과 '비슷한 사기 문장'을 돌려줌"""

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


# 규칙이 잡지 않는 광고여야 모델의 스팸 안내를 볼 수 있음 (도박 광고는 규칙이 '주의'로 올림: test_spam_ads.py)
SPAM_AD = "오늘만 특별 이벤트 지금 친구 추가하시면 커피 쿠폰 드려요 많은 참여 바랍니다"


def test_spam_like_message_gets_spam_notice_without_raising_risk(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.05, spam=0.97)
    data = _check(client, SPAM_AD)
    assert data["risk"] == "low"
    assert "자체 AI 모델: 광고·스팸 문자와 비슷함" in data["signals"]
    assert "스팸" in data["summary"] and any("118" in a for a in data["actions"])


def test_spam_notice_needs_high_spam_probability(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.05, spam=SPAM_THRESHOLD - 0.01)
    assert "자체 AI 모델: 광고·스팸 문자와 비슷함" not in _check(client, SPAM_AD)["signals"]


def test_scam_verdict_wins_over_spam(client, wide):
    services.classifier = ThreeWayClassifier(scam=0.99, spam=0.95)
    data = _check(client, SPAM_AD)
    assert data["risk"] != "low" and "자체 AI 모델: 광고·스팸 문자와 비슷함" not in data["signals"]


def test_similar_examples_go_into_user_llm_prompt(client):
    services.classifier = ThreeWayClassifier(scam=0.5, spam=0.0, examples=["예시 사기 문장 하나"])
    data = _check(client, GRAY_FAMILY)
    assert data["llm_request"] is not None
    assert "말투가 비슷한 사기 메시지 예시" in data["llm_request"]["prompt"]
    assert "예시 사기 문장 하나" in data["llm_request"]["prompt"]
    assert services.classifier.runs == 1  # 예시와 판정이 모델 한 번을 같이 씀 (가짜 모델은 캐시가 없어 호출 수로 확인)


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
