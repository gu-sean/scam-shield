import pytest

from app.detection.masking import hash_identifier, mask_text
from app.detection.scoring import needs_llm, risk_level, score
from app.detection.text_rules import analyze_text, extract_urls


def labels(text: str) -> set[str]:
    return {s.code for s in analyze_text(text)}


def test_family_impersonation_message():
    msg = "엄마 나 폰 액정 깨져서 수리 맡겼어 이 번호로 연락해. 급하게 송금할 데가 있어"
    assert {"PHONE_BROKEN", "NEW_NUMBER", "FAMILY_CALL", "URGENT_TRANSFER"} <= labels(msg)


def test_secondhand_scam_message():
    msg = "카톡으로 대화해요. 안전결제 링크 보내드릴게요. 택배 거래만 가능합니다"
    assert {"MOVE_MESSENGER", "FAKE_SAFE_PAY", "DELIVERY_ONLY"} <= labels(msg)


def test_ordinary_message_has_no_signals():
    assert labels("내일 점심 12시에 회사 앞에서 볼까? 늦으면 연락할게") == set()


def test_extract_urls_handles_smishing_tlds_and_particles():
    assert extract_urls("결과 확인 nhis-check.cc") == ["nhis-check.cc"]
    assert extract_urls("증거사진 bit.ly/3trash9") == ["bit.ly/3trash9"]
    assert extract_urls("kb-safe.help로 접속") == ["kb-safe.help"]  # 조사가 바로 붙어도 잡음
    assert extract_urls("gov24-support.kr.co 신청") == ["gov24-support.kr.co"]


def test_extract_urls_ignores_non_urls():
    for text in ("파일 report.pdf 와 v1.2 버전", "3.14는 원주율", "abc.company 소개", "메일은 a@b.com 으로"):
        assert extract_urls(text) == [], text


def test_extract_urls_finds_bare_and_full_urls():
    urls = extract_urls("여기서 결제하세요 bunjang-pay.shop/order 또는 https://naevr.com/a.")
    assert "bunjang-pay.shop/order" in urls
    assert "https://naevr.com/a" in urls


def test_masking_hides_identifiers():
    masked = mask_text("010-1234-5678로 보내고 국민 123456-78-901234, 메일 hong@example.com")
    assert "1234-5678" not in masked
    assert "010-****-5678" in masked
    assert "123456-78-901234" not in masked
    assert "h***@example.com" in masked


def test_masking_accepts_dot_separators():
    """확장(extension/lib/text/mask.ts)과 같은 규칙: 점으로 구분한 번호도 가림"""
    from app.detection.masking import mask_text

    assert mask_text("010.9876.5432로 연락") == "010-****-5432로 연락"
    assert mask_text("카드 1234.5678.9012.3456") == "카드 ******"
    assert mask_text("금액 1,280,000원") == "금액 1,280,000원"


def test_masking_hides_resident_number():
    assert "900101-1234567" not in mask_text("주민번호 900101-1234567")
    assert "1234567" not in mask_text("주민번호는 9001011234567입니다")


def test_hash_identifier_ignores_formatting():
    assert hash_identifier("010-1234-5678") == hash_identifier("01012345678")


def test_scoring_thresholds():
    assert risk_level(score(["BLOCKLIST", "TYPOSQUAT"])) == "high"
    assert risk_level(score([], text_rule_count=4)) == "low"  # 문구만으로는 최대 30점
    assert risk_level(score(["TYPOSQUAT"], text_rule_count=1)) == "caution"
    assert score(["LLM_SAFE"]) == 0
    assert needs_llm(10) and needs_llm(30) and not needs_llm(75) and not needs_llm(0)
    # 이미 '주의'이고 확실한 근거가 있으면 묻지 않음. 확실한 근거 없는 '주의'는 오탐을 거르려고 물음
    assert not needs_llm(40, hard_evidence=True) and not needs_llm(60, hard_evidence=True)
    assert needs_llm(40) and needs_llm(60) and needs_llm(30, hard_evidence=True)


@pytest.mark.parametrize(
    "text",
    [
        "제 개인 계좌로 2만원 보내 주세요\n관리사무소 통하면 일주일 걸려요",
        "네이버페이 안전거래로 할게요\n제가 보내는 링크로 들어가서\n정보 입력해 주세요",
        "서울중앙지검입니다\n출석 요구에 응하지 않으시면\n구속 수사로 전환됩니다",
    ],
)
def test_line_breaks_do_not_hide_rules(text):
    one_line = {s.code for s in analyze_text(text.replace("\n", " "))}
    assert one_line
    assert one_line <= {s.code for s in analyze_text(text)}
    lines = text.split("\n")
    for head in ("[김민수] [오후 3:12] ", "2026년 12월 8일 오후 3:12, 김민수 : "):  # 카카오톡에서 복사한 이름표
        assert one_line <= {s.code for s in analyze_text("\n".join(head + line for line in lines))}
