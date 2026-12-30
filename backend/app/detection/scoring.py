"""위험도 점수표. 가중치는 평가셋 결과를 보고 조정함"""

from typing import Literal

Risk = Literal["low", "caution", "high"]

WEIGHTS: dict[str, int] = {
    # 이미 확인된 위험 목록 일치는 다른 신호 없이도 '높음'(70)이어야 함
    "BLOCKLIST": 70,  # URLhaus·사용자 신고 블랙리스트 일치
    "SAFE_BROWSING": 70,  # Google Safe Browsing 일치
    "REPORTED_IDENTIFIER": 40,  # 신고된 계좌·전화번호 일치
    # 최근 7일 안에 여러 곳에서 '주의' 이상이 나온 글 속 번호. 혼자서는 '주의'가 안 됨 (app/stores/sightings.py)
    "IDENTIFIER_SEEN_RISKY": 20,
    # 유사 도메인은 다른 신호 없이도 '주의'(40)는 되어야 함
    "TYPOSQUAT": 40,  # 보호 브랜드와 유사한 도메인
    "BRAND_IN_DOMAIN": 40,
    "NEW_DOMAIN": 20,  # 도메인 생성 30일 이내
    "NEW_CERT": 20,  # 생성일을 모르는 도메인: 인증서를 처음 받은 지 30일 이내
    "IP_HOST": 20,
    # 앞을 IP 주소로 채운 도메인(192.168.0.1.ip-verify.net)은 속이려는 의도가 분명함
    "IP_LIKE_HOST": 40,
    "USERINFO_HOST": 40,
    "HOMOGLYPH_HOST": 40,
    "GOV_LOOKALIKE": 40,
    "LURE_HOST": 40,  # 값싼 도메인에 과태료·부고·결제 이름을 붙인 주소
    "HIDDEN_ADDRESS": 40,  # 글자를 바꿔 적은 주소("ⓐkko②.com"): 필터를 피하려는 수법
    "SPLIT_WORDS": 30,  # "택*배", "대.출": 혼자서는 '주의'가 안 되고, 의심 문구가 하나라도 더 있으면 됨
    "CREDENTIAL_FORM": 10,  # 로그인·결제 입력 폼
    # 확장이 페이지 안에서 본 것 (사용자가 '로그인 화면 내용 검사'를 켰을 때만). 주소가 멀쩡한 해킹된 사이트용.
    # 앞의 둘은 혼자서도 '주의', 뒤의 둘은 정상 사이트에도 흔해 보태기만 함
    "PAGE_BRAND_MISMATCH": 40,
    "PAGE_COPIES_BRAND": 40,
    "ASKS_ALL_SECRETS": 40,
    "FORM_POSTS_ELSEWHERE": 20,
    "BRAND_IN_PATH": 20,
    # 파일 검사 (app/checks/files.py). 받은 앱 설치 파일은 그것만으로 '주의', 위험한 권한이 둘쯤 더 있으면 '높음'
    "MALWARE_HASH": 70,
    "DISGUISED_NAME": 40,
    "HIDDEN_NAME": 40,
    "TYPE_MISMATCH": 40,
    "APK_FILE": 40,
    "APK_READS_SMS": 20,
    "APK_ACCESSIBILITY": 20,
    "APK_DEVICE_ADMIN": 20,
    "APK_CALL_CONTROL": 20,
    "APK_UNREADABLE": 20,
    "APK_INSTALLS_APPS": 10,
    "APK_OVERLAY": 10,
    "SCRIPT_FILE": 40,
    "ARCHIVE_APK": 40,
    # 정상 프로그램·업무 문서에도 흔함
    "EXE_FILE": 20,
    "ARCHIVE_RUNNABLE": 20,
    "ENCRYPTED_ARCHIVE": 20,
    "OFFICE_MACRO": 20,
    "ARCHIVE_UNSEEN": 10,
    "PDF_ACTION": 20,
    "HTML_HIDDEN": 20,
    # 업무 문서가 열릴 때 바깥 서식을 부르거나, 로그인 화면이 파일로 오는 일은 드묾
    "OFFICE_REMOTE": 40,
    "HTML_LOGIN": 40,
    # 같은 수법의 문구가 3개 이상 함께 나오면 우연이 아님
    # 문구 점수는 30에서 잘리므로, 이 규칙이 없으면 RAG·LLM 없이는 텍스트가 항상 '낮음'이 됨
    "PATTERN_COMBO": 20,
    # 정상 기관·거래에서 거의 쓰지 않는 문구(안전계좌, 수수료 추가 입금 등). 문구 하나(+10)와 합쳐 '주의'
    "HIGH_RISK_PHRASE": 30,
    # 택배·과태료·보상·부고 문구 + 공식 도메인이 아닌 링크 = 스미싱 미끼 문자
    "LURE_LINK": 30,
    # 사칭 주장 + 요구가 한 메시지에 함께 나옴 (combos.SCRIPT_PAIRS)
    "SCRIPT_COMBO": 30,
    # 사기를 경고하는 문장(뉴스·주변 이야기)이고 링크가 없음. 이때는 HIGH_RISK_PHRASE·SCRIPT_COMBO도 주지 않음
    "WARNING_CONTEXT": -10,
    "LLM_RISKY": 30,
    "LLM_SAFE": -20,
    # 0점인 돈 요청·낯선 링크 메시지를 LLM이 사기로 본 경우. 규칙 근거가 없으니 '주의'까지만 올림
    "LLM_RISKY_MONEY": 40,
    # LLM 판정이 없을 때 자체 분류 모델(app/ai/classifier.py)이 사기로 본 경우. LLM과 같은 폭으로 올리되
    # 문턱을 높게 둬서 드물게만 걸림. '정상' 판정으로 깎는 쪽은 없음
    "MODEL_RISKY": 30,
    "MODEL_RISKY_MONEY": 40,
}

TEXT_RULE_WEIGHT = 10
TEXT_RULE_CAP = 30
PATTERN_COMBO_MIN = 3

# 규칙 점수가 이 구간 밖이면 LLM을 부르지 않음
# 의심 문구가 하나라도 있으면(10점) 물음: 혼자서는 약한 문구(선입금, 외부 메신저)를 LLM이 문맥으로 가름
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
    """의심 문구가 있거나(10~69점), 0점이라도 돈을 보내라는 말이나 낯선 링크가 있으면 LLM에 물음

    이미 '주의'(40점 이상)이고 확실한 근거(위험 링크·신고 번호·고위험 문구)가 있으면 묻지 않음
    LLM의 '정상' 판정은 이런 근거를 깎지 못하므로, 여기서 LLM이 하는 일은 '높음'으로 올리는 것뿐
    확실한 근거 없이 '주의'가 된 말("엄마 나 폰 액정 깨져서 수리 맡겼어 이 번호로 연락해",
    판매 글 "안심결제 안 해요 / 이체 받아요")은 계속 물어서 LLM이 오탐을 내려 줌
    """
    if value >= 40 and hard_evidence:
        return False
    return LLM_MIN <= value < LLM_SKIP_HIGH or (value == 0 and money_request)
