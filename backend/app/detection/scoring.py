"""위험도 점수표. 가중치는 평가셋 결과를 보고 조정한다."""

from typing import Literal

Risk = Literal["low", "caution", "high"]

WEIGHTS: dict[str, int] = {
    # 이미 확인된 위험 목록 일치는 다른 신호 없이도 '높음'(70)이어야 한다
    "BLOCKLIST": 70,  # URLhaus·사용자 신고 블랙리스트 일치
    "SAFE_BROWSING": 70,  # Google Safe Browsing 일치
    "REPORTED_IDENTIFIER": 40,  # 신고된 계좌·전화번호 일치
    # 유사 도메인은 다른 신호 없이도 '주의'(40)는 되어야 한다
    "TYPOSQUAT": 40,  # 보호 브랜드와 유사한 도메인
    "BRAND_IN_DOMAIN": 40,
    "NEW_DOMAIN": 20,  # 도메인 생성 30일 이내
    "IP_HOST": 20,
    # 앞을 IP 주소로 채운 도메인(192.168.0.1.ip-verify.net)은 속이려는 의도가 분명하다
    "IP_LIKE_HOST": 40,
    "USERINFO_HOST": 40,
    "HOMOGLYPH_HOST": 40,
    "GOV_LOOKALIKE": 40,
    "CREDENTIAL_FORM": 10,  # 로그인·결제 입력 폼
    # 같은 수법의 문구가 3개 이상 함께 나오면 우연이 아니다.
    # 문구 점수는 30에서 잘리므로, 이 규칙이 없으면 RAG·LLM 없이는 텍스트가 항상 '낮음'이 된다.
    "PATTERN_COMBO": 20,
    # 정상 기관·거래에서 거의 쓰지 않는 문구(안전계좌, 수수료 추가 입금 등). 문구 하나(+10)와 합쳐 '주의'
    "HIGH_RISK_PHRASE": 30,
    # 택배·과태료·보상·부고 문구 + 공식 도메인이 아닌 링크 = 스미싱 미끼 문자
    "LURE_LINK": 30,
    # 사칭 주장 + 요구가 한 메시지에 함께 나옴 (text_rules.SCRIPT_PAIRS)
    "SCRIPT_COMBO": 30,
    # 사기를 경고하는 문장(뉴스·주변 이야기)이고 링크가 없음. 이때는 HIGH_RISK_PHRASE·SCRIPT_COMBO도 주지 않는다
    "WARNING_CONTEXT": -10,
    "LLM_RISKY": 30,
    "LLM_SAFE": -20,
    # 0점인 돈 요청·낯선 링크 메시지를 LLM이 사기로 본 경우. 규칙 근거가 없으니 '주의'까지만 올린다
    "LLM_RISKY_MONEY": 40,
}

TEXT_RULE_WEIGHT = 10
TEXT_RULE_CAP = 30
PATTERN_COMBO_MIN = 3

# 2단계 점수가 이 구간 밖이면 LLM을 부르지 않는다.
# 의심 문구가 하나라도 있으면(10점) 묻는다: 혼자서는 약한 문구(선입금, 외부 메신저)를 LLM이 문맥으로 가른다.
LLM_SKIP_HIGH = 70
LLM_MIN = 10


def score(signal_codes: list[str], text_rule_count: int = 0) -> int:
    total = sum(WEIGHTS.get(code, 0) for code in set(signal_codes))
    total += min(text_rule_count * TEXT_RULE_WEIGHT, TEXT_RULE_CAP)
    return max(0, min(100, total))


def risk_level(value: int) -> Risk:
    if value >= 70:
        return "high"
    if value >= 40:
        return "caution"
    return "low"


def needs_llm(value: int, money_request: bool = False, hard_evidence: bool = False) -> bool:
    """의심 문구가 있거나(10~69점), 0점이라도 돈을 보내라는 말이나 낯선 링크가 있으면 LLM에 묻는다.

    이미 '주의'(40점 이상)이고 확실한 근거(위험 링크·신고 번호·고위험 문구)가 있으면 묻지 않는다.
    LLM의 '정상' 판정은 이런 근거를 깎지 못하므로, 여기서 LLM이 하는 일은 '높음'으로 올리는 것뿐이다.
    확실한 근거 없이 '주의'가 된 말("엄마 나 폰 액정 깨져서 수리 맡겼어 이 번호로 연락해",
    판매 글 "안심결제 안 해요 / 이체 받아요")은 계속 물어서 LLM이 오탐을 내려 준다.
    """
    if value >= 40 and hard_evidence:
        return False
    return LLM_MIN <= value < LLM_SKIP_HIGH or (value == 0 and money_request)
