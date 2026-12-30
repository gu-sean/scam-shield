"""탐지 파이프라인: 규칙 → DB·RAG → (애매할 때만) LLM."""

import logging
import re
import threading
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

import psycopg
from psycopg_pool import PoolTimeout

from app import services
from app.classifier import (
    CLASSIFIER_THRESHOLD,
    CLASSIFIER_WIDE_THRESHOLD,
    LONG_TEXT_THRESHOLD,
    SPAM_THRESHOLD,
    Analysis,
)
from app.detection.domain import (
    analyze_url,
    extract_host,
    is_known_site,
    is_official_host,
    is_official_link,
    official_brand,
    redirect_targets,
)
from app.detection.masking import hidden_address, mask_text
from app.detection.scoring import PATTERN_COMBO_MIN, WEIGHTS, needs_llm, risk_level, score
from app.detection.text_rules import (
    LURE_CODES,
    analyze_text,
    extract_urls,
    guess_scam_type,
    install_request,
    money_request,
    rule_view,
    script_combo,
    sensitive_request,
    warning_context,
)
from app.llm import SCHEMA, SYSTEM_PROMPT, LlmVerdict, build_prompt
from app.safe_browsing import ADVISORY_URL, ATTRIBUTION, SafeBrowsingMatch
from app.schemas import (
    CheckTextRequest,
    CheckTextResponse,
    CheckUrlRequest,
    CheckUrlResponse,
    LlmRequest,
    Reason,
    SimilarCase,
)
from app.sightings import Checker

log = logging.getLogger(__name__)

# 자체 모델은 한 번에 하나만 실행함 (CPU 2개 VM: 긴 대화 하나에 약 1초). 자리가 날 때까지 이만큼만 기다리고,
# 넘으면 모델 없이 규칙으로만 판정함. 그 결과는 캐시하지 않음 (한가할 때 다시 오면 모델까지 봄)
MODEL_WAIT_SECONDS = 2.0
_model_slot = threading.Semaphore(1)


def model_analysis(masked: str) -> Analysis | None:
    """모델 판정(사기·스팸 확률, 문장 벡터). 모델이 바쁘거나 실패하면 None (판정에 쓰지 않음)"""
    if not _model_slot.acquire(timeout=MODEL_WAIT_SECONDS):
        log.warning("분류 모델 대기 %.0f초 초과: 규칙만으로 판정", MODEL_WAIT_SECONDS)
        return None
    try:
        started = time.perf_counter()
        clf = services.classifier
        prob = clf.analyze(masked) if hasattr(clf, "analyze") else Analysis(clf.scam_probability(masked))
        if (spent := time.perf_counter() - started) > 1.5:
            log.info("분류 모델 %.1f초 (글 %d자)", spent, len(masked))
        return prob
    except Exception as e:  # 모델 오류로 검사 전체가 실패하지 않게
        log.warning("분류 모델 오류: %s", type(e).__name__)
        return None
    finally:
        _model_slot.release()


# 뉴스 댓글·의견과 배송 끝났다는 알림. 모델은 거친 말투와 '고객센터로 연락'을 사기와 헷갈림
# 규칙이 아무것도 못 봤고, 연락처·링크·돈·행동 요구도 없을 때만 모델 판정을 쓰지 않음
_OPINION = re.compile(
    r"대통령|국회|탄핵|여야|정치인|국민들?(?:이|은(?!행)|을|의|한테|에게)|서민(?:은|만|들)|친일파|시위|단통법|상폐|전기요금"
    r"|박근혜|최순실|정유라|이재용|좌파|우파|촛불"
)
_DELIVERED = re.compile(r"주문하신[^\n]{0,50}배송\s?(?:을\s?)?완료")
_HANDLE = re.compile(
    r"\d{3}|https?:|www|\.[a-z]{2}|카톡|텔레|라인|문의|신청|클릭|눌러|링크|계좌|입금|송금|현금|자산|보내\s?(?:주|줘|세)"
    r"|대출|투자|수익|당첨|상담|가입|지원금|환급|환불|인증|출석|비밀\s?번호|앱",
    re.I,
)


# "임대인 본인 확인하시고 임대인 명의 계좌로 계약금 입금해 주세요": 우리가 권하는 확인 방법 그대로
# 대신 받거나 확인을 미루거나 재촉하는 말이 섞이면 모델 판정을 그대로 씀
_OWNER_ACCOUNT = re.compile(
    r"(?:임대인|집주인|소유자|소유주)\s?(?:분\s?)?(?:본인\s?)?명의(?:의|로\s?된)?\s?(?:계좌|통장)"
)
_OWNER_DODGE = re.compile(
    r"대신|대리|위임|해외|외국|먼저|미리|오늘|지금|바로|당장|급|선착|다른\s?(?:분|사람)|관리인|가족|배우자|아들|딸|지인"
    r"|나중|못\s?(?:보|봐)|안\s?(?:보|되)|없|말고|아니|문제|생략|신탁|링크|https?:|www|\d{6}"
)


def owner_account_advice(text: str) -> bool:
    return bool(_OWNER_ACCOUNT.search(text)) and len(text) <= 200 and not _OWNER_DODGE.search(text)


# "신청하신 카드가 오늘 배송됩니다. 본인 수령만 가능하니 신분증 준비 부탁드립니다": 카드사가 실제로 보내는 안내
# 가짜 카드 배송은 '신청한 적 없으면 연락하라'며 번호나 링크를 줌
_CARD_ARRIVES = re.compile(r"카드[^\n]{0,20}(?:배송|배달|전달)[^\n]{0,40}(?:본인|신분증)")
_CARD_BAIT = re.compile(
    r"\d{4}|https?:|www|\.[a-z]{2}|링크|전화|연락|문의|상담|접수|아니|않|없|취소|사고|도용|눌러|클릭|보내|사진|앱|비밀|번호|입금",
    re.I,
)


def card_delivery_notice(text: str) -> bool:
    return bool(_CARD_ARRIVES.search(text)) and len(text) <= 200 and not _CARD_BAIT.search(text)


_SHOP_CLOSING = re.compile(r"고객센터(?:로|에)?\s?(?:연락|문의)[^\n]{0,15}상담[^\n]{0,10}")  # 번호 없는 쇼핑몰 맺음말


def harmless_topic(text: str) -> bool:
    if _DELIVERED.search(text):
        text = _SHOP_CLOSING.sub("", text)
    return bool(_OPINION.search(text) or _DELIVERED.search(text)) and not _HANDLE.search(text)


# bge-m3 코사인 유사도가 이 이상인 사례만 보여주거나 LLM에 넘김 (정상 메시지 중앙값 0.51 바로 위)
SIMILAR_CASE_DISPLAY_MIN = 0.53
# 결과에 보여 줄 사례 수. 판정한 수법과 유형이 같은 것만 보여 주므로 넉넉히 찾은 뒤 거름
# 사례가 길면 '이렇게 하세요'가 아래로 밀리므로 둘까지만
SIMILAR_CASE_SEARCH = 8
SIMILAR_CASE_SHOW = 2

ACTIONS: dict[str | None, list[str]] = {
    "impersonation": [
        "원래 알던 번호로 전화해 본인인지 확인하세요",
        "이미 보냈다면 바로 112나 은행에 지급정지를 요청하세요",
    ],
    "secondhand": [
        "채팅과 결제는 거래 앱 안에서만 하세요",
        "상대가 보낸 결제 링크는 누르지 말고, 앱에서 결제하세요",
    ],
    "phishing": [
        "링크는 누르지 말고 공식 앱이나 사이트를 직접 여세요",
        "이미 입력했다면 비밀번호를 바꾸고 해당 기관에 알리세요",
    ],
    None: ["보낸 사람에게 원래 알던 번호로 직접 물어보세요"],
}

# 주제별 행동 안내. 규칙이 처음 보는 문장을 잘 못 잡는 두 분야(집 계약·받은 전화)는 위험도가 '낮음'이어도
# 그 주제라면 확인할 점을 알려 줌. 판정이 아니라 누구에게나 맞는 확인 방법임
HOUSING_TOPIC = re.compile(
    r"전세|월세|원룸|투룸|오피스텔|보증금|가계약|계약금|잔금|등기(?!\s?(우편|발송|수령|소포|배송))|집주인|임대|세입자|전입\s?신고|확정\s?일자"
    r"|선순위|근저당|신탁|급매|임대차"
)
CALL_TOPIC = re.compile(r"전화|통화|ars|자동\s?응답", re.I)
# 전화 이야기 중 돈·계좌·비밀번호·앱이 나올 때만 ("엄마가 전화로 김치 가지러 오래"는 빼기)
CALL_MONEY = re.compile(
    r"돈|현금|계좌|통장|이체|송금|입금|비번|비밀\s?번호|인증|otp|카드|주민\s?번호|앱|설치|원격", re.I
)
TOPIC_ACTIONS = {
    "housing": [
        "계약금·보증금은 집주인 본인 계좌로만 보내세요. 등기부등본에 나온 소유자와 이름이 같아야 합니다",
        "계약 전에 집을 직접 보고 등기부등본을 확인하세요. 전세보증보험에 가입할 수 있는지도 확인하세요",
    ],
    "call": [
        "전화로 시키는 이체나 앱 설치는 하지 마세요. 수사기관·금융회사는 전화로 현금이나 비밀번호를 요구하지 않습니다",
        "전화를 끊고 공식 대표번호로 직접 걸어 사실인지 확인하세요",
    ],
    "id_theft": [
        "알려 준 번호 말고, 공식 홈페이지의 대표번호로 직접 확인하세요",
        "돈을 옮기지 마세요. 주민센터·통신사·카드사는 명의 도용을 이유로 돈을 옮기라고 하지 않습니다",
    ],
    "customs": [
        "관세·통관 비용은 담당자 개인 계좌나 문자 링크로 받지 않습니다. 돈을 보내지 마세요",
        "관세는 관세청 유니패스에서 직접 조회하고 내세요. unipass.customs.go.kr에서 송장 번호로 볼 수 있습니다",
    ],
    "exam_fraud": [
        "시험 문제 유출·점수 조작·무시험 자격증은 사기이거나 불법입니다. 돈을 보내지 마세요",
        "시험 주관 기관의 공식 사이트에서만 확인하세요. 국가 자격증은 큐넷(q-net.or.kr)입니다",
    ],
    "remote_app": [
        "원격 앱은 설치하지 말고 접속 번호도 알려 주지 마세요. 환불·수리는 공식 앱이나 서비스센터에서 하세요",
        "이미 설치했다면 인터넷을 끊고 앱을 지우세요. 그다음 은행에 전화해 지급정지를 요청하세요",
    ],
    "withdraw_fee": [
        "출금 수수료를 먼저 내지 마세요. 수수료는 원래 출금액에서 떼므로, 먼저 내라는 곳은 사기입니다",
        "정산 상태는 거래소·게임의 공식 앱이나 고객센터에서 확인하세요",
    ],
    "refund_fee": [
        "보증금·환불금을 돌려주는데 수수료를 먼저 받는 곳은 없습니다. 돈을 보내지 마세요",
        "계약한 회사의 앱이나 대표 번호로 환불 상태를 직접 확인하세요",
    ],
    "pet_sale": [
        "운송·검역 중이라며 '돌려준다'는 돈을 계속 요구하는 분양은 사기입니다. 더 보내지 마세요",
        "반려동물은 직접 가서 보고 데려오세요. 보호소·분양처와 계약서도 쓰세요",
    ],
    "fast_track": [
        "등급 심사·입소·검사 순서는 돈으로 앞당길 수 없습니다. 사례비·소개비를 보내지 마세요",
        "해당 기관의 대표 번호로 직접 확인하세요. 건보공단, 병원, 요양 시설에 순서와 절차를 물어보면 됩니다",
    ],
    "ritual": [
        "부적·굿·기도를 안 하면 가족이 다친다며 겁을 주고 돈을 요구하는 것은 흔한 사기 수법입니다. 돈을 보내지 마세요",
        '"가족에게 말하면 효험이 없다"는 말은 상의를 막으려는 것입니다. 보내기 전에 가족과 먼저 이야기하세요',
        "이미 보냈다면 은행에 지급정지를 요청하고 경찰(112)에 신고하세요",
    ],
    "auction": [
        "법원 경매 보증금·잔금은 법원에, 공매 입찰 보증금은 온비드 안에서 냅니다. "
        "개인·사무실 계좌나 문자 링크로 보내지 마세요",
        "대리 입찰은 법무사·변호사처럼 자격 있는 사람에게만 맡기세요. "
        "위임장을 쓰고, 사건 번호는 법원 경매정보·온비드에서 직접 확인하세요",
    ],
    "apartment": [
        "관리비·공사 분담금은 관리비 고지서의 단지 계좌로만 냅니다. 관리소장·동대표 개인 계좌로 보내지 마세요",
        "소방·가스 점검원은 물건을 팔거나 과태료를 그 자리에서 받지 않습니다. 관리사무소에 직접 전화해 확인하세요",
    ],
    "free_item": [
        "공짜로 준다며 운송비·배송비를 먼저 보내라는 것은 흔한 사기입니다. "
        "운송비는 물건을 받을 때 기사님께 직접 내세요",
        "가능하면 직접 가서 물건을 보고 가져오세요",
    ],
    "memorial": [
        "봉안당·묘지 분양권을 더 사지 마세요. 비싸게 되사 준다며 돈만 받고 사라지는 사기입니다",
        "분양권을 팔거나 사기 전에 그 시설에 직접 전화해 확인하세요",
    ],
    "extortion": [
        "해킹·녹화했다는 협박은 대부분 거짓입니다. 돈이나 코인을 보내지 말고 답장도 하지 마세요",
        "메시지를 캡처해 두고 112에 신고하세요. "
        "경찰청 사이버범죄 신고시스템(ecrm.police.go.kr)에서도 신고할 수 있습니다",
    ],
    "password_ask": [
        "어떤 기관·회사도 지금 쓰는 비밀번호나 카드 번호를 문자로 묻지 않습니다. 알려 주지 마세요",
        "이미 알려 줬다면 바로 비밀번호를 바꾸고 2단계 인증을 켜세요",
    ],
    "gov_payout": [
        "수수료나 카드 번호·주민번호를 보내지 마세요. 정부 지원금은 수수료가 없고, 문자로 비밀번호를 묻지 않습니다",
        "지원금은 공식 사이트나 주민센터에서 신청하세요. 정부24(gov.kr)·홈택스·카드사 앱에서 볼 수 있습니다",
    ],
    "side_job": [
        "돈을 내지 마세요. 먼저 돈을 내게 하는 부업·알바는 사기입니다. 이미 냈어도 돌려받으려고 더 내지 마세요",
        "이미 보냈다면 은행에 지급정지를 요청하고 112에 신고하세요. 보낸 계좌와 대화 내용도 캡처해 두세요",
    ],
    "invest_tip": [
        "내부 정보·수익 보장을 약속하는 투자 권유는 사기이거나 불법입니다. 돈을 보내지 마세요",
        "정식 금융회사인지 먼저 확인하세요. 금융감독원 파인(fine.fss.or.kr)에서 볼 수 있습니다",
    ],
    "mail_login": [
        "메일 속 링크·첨부로 로그인하지 마세요. 회사 포털이나 서비스 앱을 직접 열어 확인하세요",
        "이미 암호를 넣었다면 바로 바꾸세요. 회사 보안 담당자나 서비스 고객센터에도 알리세요",
    ],
    "fake_deposit": [
        "입금 캡처·영수증은 쉽게 만들 수 있습니다. 은행 앱이나 거래 앱에서 돈이 실제로 들어온 것을 본 뒤에 보내세요",
        "더 보냈다는 돈은 직접 돌려주지 마세요. 은행에 연락해 받은 계좌로 돌려주는 반환 절차를 밟으세요",
    ],
    "ticket_account": [
        "계정째 넘기는 티켓은 판매자가 언제든 취소·재판매할 수 있습니다. 예매처의 공식 양도 기능으로만 거래하세요",
    ],
    "qr": [
        "붙어 있는 QR로 돈을 내지 마세요. 기관·회사의 공식 앱이나 홈페이지에서 직접 조회하고 납부하세요",
        "이미 정보를 넣었다면 카드사와 은행에 바로 알리세요. 카드번호·은행 로그인·OTP를 정지할 수 있습니다",
    ],
    "gift_pin": [
        "상품권 핀번호를 보내지 마세요. 돈을 보내는 것과 같고 되돌릴 수 없습니다",
        "메신저 말고 원래 알던 전화번호로 직접 걸어 본인인지 확인하세요",
    ],
    "rental_loan": [
        "내 이름으로 휴대폰을 빌리거나 개통하지 마세요. "
        "돈을 준다며 시키는 것은 불법 사금융이고, 요금과 위약금은 내가 물어야 합니다",
        "이미 계약했다면 금융감독원 1332에 상담하세요",
    ],
    "school_fee": [
        "학교 돈(수학여행·방과후·급식비)은 스쿨뱅킹이나 학교 계좌로 냅니다. 개인 계좌로 보내지 마세요",
        "학교 대표 번호로 행정실에 직접 전화해 안내가 맞는지 확인하세요",
    ],
    "accident": [
        "사고 합의는 보험사·경찰을 거치고 만나서 합의서를 쓴 뒤 합니다. 문자로 받은 계좌로 합의금을 보내지 마세요",
        "사고 접수는 내 보험사 대표번호나 앱으로 직접 확인하세요. 문자 속 링크는 누르지 마세요",
    ],
    "small_business": [
        "링크 말고 사장님 사이트에 직접 로그인하세요. "
        "배달앱·지도 앱의 광고·정산 계좌·리뷰 신고는 모두 그 안에서 하고, 링크로 계좌 비밀번호를 받는 곳은 없습니다",
        "돈을 먼저 보내지 마세요. 검색 순위나 리뷰 삭제를 보장한다는 말도 믿지 마세요",
        "단말기·가맹점 문의는 대표번호로 확인하세요. "
        "번호는 카드 뒷면이나 가맹점 계약서에 있습니다. 남는 돈을 대신 보내 달라는 주문은 받지 마세요",
    ],
    "foreign_resident": [
        "개인 계좌로 수수료·알선비를 보내지 마세요. "
        "체류 연장·비자·사업장 변경은 하이코리아(hikorea.go.kr)나 출입국·외국인관서, 고용센터에서만 합니다",
        "외국인종합안내센터 1345에 물어보세요. 해외에서는 +82-2-1345입니다. "
        "협박을 받았다면 돈을 보내지 말고 112에 신고하세요",
        "본국 송금은 은행·등록된 해외송금 업체로만 하세요. 개인 계좌로 원화를 보내는 대행은 돈을 잃기 쉽습니다",
    ],
    "home_service": [
        "관리사무소·가스·설치 기사는 방문 전에 개인 계좌로 출장비·자재비를 받지 않습니다. "
        "관리사무소나 업체 대표번호로 직접 전화해 확인하세요",
        "공사·수리비는 계약서·견적에 먼저 동의하고 끝난 뒤 카드로 내세요. "
        "맡긴 물건을 폐기하겠다며 추가 비용을 재촉하면 업체 대표번호로 확인하세요",
    ],
    "resale_fee": [
        "진짜 매입·위탁 업체는 감정·보관 비용을 판매 대금에서 빼거나 매장에서 받습니다. "
        "파는 사람이 먼저 돈을 보내지 마세요",
        "세관·관부가세는 받는 사람 이름으로 직접 내야 합니다. 남의 관부가세를 대신 내 주지 마세요",
    ],
    "win_fee": [
        "당첨 상품을 받으려고 확인비·수수료를 내는 일은 없습니다. "
        "응모한 공식 앱·사이트에서 당첨 여부를 직접 확인하세요",
        "무료 샘플이라며 배송비만 결제하라는 링크에 카드 정보를 넣지 마세요. 정기결제가 걸릴 수 있습니다",
    ],
    "sangjo": [
        "문자를 보고 이관 비용을 내지 마세요. "
        "상조 회사 폐업·이관 여부와 남은 돈은 공정거래위원회 '내상조 찾아줘'에서 확인하세요",
        "이미 냈다면 은행에 지급정지를 요청하고 112에 신고하세요. 입금 내역도 챙겨 두세요",
    ],
    "full_prepay": [
        "오늘만 싸다며 전액을 먼저 달라는 곳은 피하세요. "
        "계약서를 쓰고 카드로 나눠 내면 문제가 생겨도 돌려받기 쉽습니다",
        "대표·개인 계좌로 전액을 보내지 마세요. 사업자 정보를 확인한 뒤 거래하세요",
    ],
    "car_takeover": [
        "명의를 넘기기 전에는 돈을 보내지 마세요. 리스·할부 승계는 리스사·캐피탈사 심사를 거쳐야 합니다",
        "명의 이전 없이 타라는 차는 대포차입니다. 산 사람도 처벌받을 수 있으니 거래하지 마세요",
    ],
    "arrears": [
        "공공요금·세금은 고지서나 공식 앱으로만 내세요. 한전·위택스·홈택스·건강보험은 담당자 계좌로 받지 않습니다",
        "밀린 돈이 있는지 대표번호로 직접 확인하세요. 한전 123, 건강보험 1577-1000입니다",
    ],
    "sns_account": [
        "문자·DM 속 링크로 로그인하지 마세요. 인증 배지·저작권 신고·계정 정지는 앱 안의 알림·설정에서만 확인하세요",
        "이미 로그인했다면 비밀번호를 바꾸고 2단계 인증을 켜세요. 앱의 계정 센터에서 로그인 기록도 확인하세요",
    ],
    "wallet_seed": [
        "복구 문구·개인키는 어디에도 입력하거나 보내지 마세요. 지갑 그 자체라서 거래소·지갑 회사는 절대 묻지 않습니다",
        "이미 입력했다면 남은 자산을 새 지갑으로 바로 옮기세요. 경찰(112)과 거래소 고객센터에도 알리세요",
    ],
    "home_access": [
        "택배·관리실은 도어락 번호나 집 비는 시간을 묻지 않습니다. "
        "알려 주지 말고, 관리사무소·택배사 대표번호로 직접 확인하세요",
        "이미 알려 줬다면 비밀번호를 바로 바꾸세요. 낯선 사람이 오가면 경찰(112)에 알리세요",
    ],
    "child_hurt": [
        "아이 학교·담임 선생님이나 아이에게 직접 전화해 확인하세요. 진짜 학교·병원은 아이 이름을 묻지 않습니다",
        "아이 정보를 보내지 마세요. 데려간다는 말이 걱정되면 바로 112에 신고하세요",
    ],
    "money_mule": [
        "남의 돈을 받아 옮겨 주면 사기 피해금 세탁에 쓰여, 계좌 주인도 처벌받고 계좌가 막힙니다. "
        "계좌를 빌려주지 마세요",
        "이미 돈이 들어왔다면 옮기지 마세요. 은행에 알리고 경찰(112)에 신고하세요",
    ],
    "overseas_prepay": [
        "환전·비자·학비는 은행·대사관·학교를 통해 직접 처리하세요. 개인에게 먼저 돈을 보내지 마세요",
        "이미 보냈다면 은행에 지급정지를 요청하고 112에 신고하세요. 대화 내용도 캡처해 두세요",
    ],
    "embassy": [
        "대사관·출입국은 문자로 벌금을 매기지 않습니다. 하이코리아나 외국인종합안내센터(1345)에서 직접 확인하세요",
        "문자 속 계좌로 돈을 보내지 마세요",
    ],
    "off_app": [
        "앱 밖에서 보낸 돈은 앱이 보호하지 못합니다. 예약·결제는 앱 안에서만 하세요",
        "이미 보냈다면 은행에 지급정지를 요청하고 112에 신고하세요. 대화 내용도 캡처해 두세요",
    ],
    "membership": [
        "회원권은 카드 할부로 내면 폐업 때 카드사에 할부 항변을 신청해 남은 돈을 돌려받을 수 있습니다. "
        "현금·개인 계좌로 내지 마세요",
        "이미 냈다면 한국소비자원 1372에 상담하세요",
    ],
    "hostage_fee": [
        "계약서에 없는 돈은 그 자리에서 보내지 않아도 됩니다. 계약서와 견적서를 보여 주세요",
        "짐·차량·반려동물을 돌려주지 않으면 경찰(112)에 신고하세요",
    ],
    "land_share": [
        "계약 전에 개발 계획을 직접 확인하세요. "
        "등기부등본과 토지이음(토지이용계획)에서 볼 수 있고, 땅값 상승을 보장하는 사람은 없습니다",
        "지분으로 산 땅은 팔기도 개발하기도 어렵습니다. 이미 계약했다면 금융감독원 1332나 경찰(112)에 상담하세요",
    ],
    "lotto_pick": [
        "로또 번호는 추첨이라 누구도 맞힐 수 없습니다. 회비를 내지 마세요",
        "이미 냈다면 한국소비자원 1372에 상담하세요. 결제 내역도 남겨 두세요",
    ],
    "apk": [
        "문자로 받은 설치 파일(.apk)은 열지 마세요. 진짜 앱은 앱 마켓에서만 받습니다",
        "이미 설치했다면 비행기 모드로 바꾸고 앱을 지우세요. "
        "그다음 휴대폰 대리점이나 118(인터넷진흥원)에서 점검받으세요",
    ],
}
# 규칙으로 고르는 주제 안내 (낱말보다 정확함)
CODE_TOPICS = (
    (frozenset({"ID_THEFT_CALLBACK", "BREACH_BAIT", "CALL_REDIRECT_NUMBER"}), "id_theft"),
    (frozenset({"PHONE_RENTAL_LOAN", "LOAN_VIA_BIZ_REGISTRATION"}), "rental_loan"),
    (frozenset({"HACK_EXTORTION"}), "extortion"),
    (frozenset({"CUSTOMS_PERSONAL_ACCOUNT"}), "customs"),
    (frozenset({"ACADEMIC_FRAUD", "NO_EXAM_CERT"}), "exam_fraud"),
    (frozenset({"REFUND_REMOTE_APP", "REMOTE_ACCESS_NUMBER"}), "remote_app"),
    (frozenset({"SCHOOL_FEE_PERSONAL_ACCOUNT"}), "school_fee"),
    (frozenset({"APK_FILE_INSTALL"}), "apk"),
    (frozenset({"SEED_PHRASE_ASK", "AIRDROP_GAS_PREPAY"}), "wallet_seed"),
    (frozenset({"VERIFIED_BADGE_FEE", "ACCOUNT_APPEAL_LURE"}), "sns_account"),
    (frozenset({"ARREARS_PRIVATE_ACCOUNT", "SEIZURE_RELEASE_CALL", "PENALTY_PERSONAL_ACCOUNT"}), "arrears"),
    (frozenset({"CAR_TAKEOVER_PREPAY", "NO_TITLE_TRANSFER_CAR", "RENTAL_DEPOSIT_PROXY"}), "car_takeover"),
    (frozenset({"SANGJO_TRANSFER_FEE"}), "sangjo"),
    (
        frozenset(
            {"SETTLEMENT_TRANSFER_PRESSURE", "DRIVER_DAMAGE_PAY", "ACCIDENT_VIDEO_LURE", "RENTAL_DAMAGE_PERSONAL"}
        ),
        "accident",
    ),
    (
        frozenset({"HOME_SERVICE_PREPAY", "CASH_BEFORE_CONTRACT", "INSPECTION_FINE_VENDOR", "PAY_OR_DISPOSE_THREAT"}),
        "home_service",
    ),
    (
        frozenset(
            {
                "CONNECTION_BROKER_FEE",
                "SILENCE_FOR_MONEY",
                "UNLICENSED_REMITTANCE",
                "DEPORTATION_LINK_LURE",
                "IMMIGRATION_FEE_PERSONAL",
            }
        ),
        "foreign_resident",
    ),
    (
        frozenset({"OVERPAY_FORWARD", "REVIEW_REMOVAL_FEE", "RANKING_GUARANTEE_PREPAY", "MERCHANT_INFO_BY_TEXT"}),
        "small_business",
    ),
    (frozenset({"SELLER_FEE_BEFORE_PAYOUT", "CUSTOMS_PROXY_PAY"}), "resale_fee"),
    (frozenset({"WIN_CLAIM_FEE", "FREE_SAMPLE_SHIPPING_LURE", "EXTRA_SHIPPING_LINK_LURE"}), "win_fee"),
    (frozenset({"FULL_PREPAY_PRESSURE", "PREPAY_PERSONAL_ACCOUNT", "CLOSING_TRANSFER_FEE"}), "full_prepay"),
    (frozenset({"DOOR_CODE_ASK", "HOME_EMPTY_ASK"}), "home_access"),
    (frozenset({"CHILD_HURT_INFO_ASK"}), "child_hurt"),
    (frozenset({"MONEY_MULE_ASK"}), "money_mule"),
    (frozenset({"PRIVATE_FX_PREPAY", "TUITION_PROXY_PAY", "VISA_GUARANTEE_PREPAY"}), "overseas_prepay"),
    (frozenset({"EMBASSY_FINE"}), "embassy"),
    (frozenset({"OFF_APP_PREPAY"}), "off_app"),
    (frozenset({"CLOSING_SALE_PERSONAL_CASH"}), "membership"),
    (frozenset({"GOODS_HOSTAGE_FEE"}), "hostage_fee"),
    (frozenset({"LAND_SHARE_GUARANTEE"}), "land_share"),
    (frozenset({"LOTTO_PICK_FEE"}), "lotto_pick"),
    (frozenset({"WITHDRAW_FEE_PREPAY"}), "withdraw_fee"),
    (frozenset({"REFUND_FEE_PREPAY"}), "refund_fee"),
    (frozenset({"PET_TRANSIT_FEE"}), "pet_sale"),
    (frozenset({"FREE_ITEM_SHIPPING_FEE"}), "free_item"),
    (frozenset({"APPRAISAL_FEE_RESALE"}), "resale_fee"),
    (frozenset({"BUYBACK_EXTRA_PURCHASE"}), "memorial"),
    (frozenset({"AUCTION_PAY_PRIVATE", "AUCTION_DEPOSIT_LINK"}), "auction"),
    (frozenset({"SAFETY_CHECK_UPSELL", "HOUSING_FEE_PERSONAL"}), "apartment"),
    (frozenset({"FEAR_RITUAL_FEE"}), "ritual"),
    (frozenset({"INSIDER_FAST_TRACK", "QUEUE_JUMP_FEE", "GRADE_GUARANTEE_AGENCY"}), "fast_track"),
    (
        frozenset(
            {
                "CURRENT_PASSWORD_ASK",
                "PERSONAL_CARD_REPLY",
                "ID_AND_CARD_PIN",
                "LICENSE_CARD_ASK",
                "CARD_PHOTO_ASK",
                "SIM_SWAP_ID_PHOTO",
                "ID_AND_PASSWORD_REPLY",
                "REFUND_ID_REPLY",
                "RRN_BACK_REPLY",
                "FAMILY_DOC_CHAT",
                "ACCOUNT_PIN_ASK",
                "ID_PHOTO_BY_TEXT",
            }
        ),
        "password_ask",
    ),
    (frozenset({"GOV_FEE_PREPAY", "CARD_DETAIL_ASK", "ID_AND_CERT_ASK", "BENEFIT_BROKER_FEE"}), "gov_payout"),
    (frozenset({"TASK_PREPAY", "JOB_JOIN_FEE", "FEE_FOR_GUARANTEED_INCOME"}), "side_job"),
    (frozenset({"INSIDER_TIP"}), "invest_tip"),
    (frozenset({"MAIL_CREDENTIAL_FORM", "DOC_SHARE_LOGIN"}), "mail_login"),
    (frozenset({"FAKE_DEPOSIT_PROOF"}), "fake_deposit"),
    (frozenset({"ACCOUNT_HANDOVER_TICKET"}), "ticket_account"),
    (frozenset({"QR_CREDENTIAL", "QR_LURE"}), "qr"),
    (frozenset({"GIFT_PIN_ASK", "GIFT_CARD_FIRST"}), "gift_pin"),
)


# 경고한 글의 요약과 안내를 수법에 맞춤. 규칙의 '사칭' 유형에는 가족 말고도 검찰·대출·투자·부업·협박이 모두 들어 있어,
# 그대로 두면 "가족을 사칭"·"기존 번호로 전화해 본인인지 확인"이라는 틀린 안내가 나옴. 위에서부터 처음 맞는 것을 씀
_FAMILY = r"엄마|아빠|어머니|아버지|아들|딸|여보|자기야|누나|언니|오빠|형(?=[\s,아])|이모|고모|삼촌|할머니|할아버지"
SITUATIONS: tuple[tuple[re.Pattern[str], str, list[str]], ...] = (
    (
        re.compile(
            r"납치|(아들|딸|아드님|따님|아이|가족|남편|아내|부모)[^\n]{0,20}데리고\s?있|몸값|다친다|죽인다|해친다"
        ),
        "가족을 해치겠다고 협박해 돈을 요구하는 수법과 비슷합니다",
        [
            "돈을 보내지 마세요. 다른 전화로 가족에게 직접 연락해 안전한지 확인하세요",
            "연락이 닿지 않으면 바로 112에 신고하세요",
        ],
    ),
    (
        re.compile(
            r"(영상|사진|녹화|연락처|해킹)[^.!?]{0,60}(유포|퍼뜨|뿌리|지워\s?(줄|드)|보내겠|보낸다)|유포[^\n]{0,20}(협박|하겠|합니다)"
        ),
        "사진이나 영상을 퍼뜨리겠다고 협박해 돈을 요구하는 수법과 비슷합니다",
        TOPIC_ACTIONS["extortion"],
    ),
    (
        re.compile(r"(체크\s?카드|통장|(?<![가-힣])카드)[^\n]{0,25}(퀵|택배|빌려|대여|양도)"),
        "통장이나 카드를 넘겨받아 범죄에 쓰는 수법과 비슷합니다",
        [
            "통장·카드를 보내지 마세요. 빌려준 사람도 처벌받을 수 있습니다",
            "이미 보냈다면 은행에 전화해 카드와 계좌를 정지하세요. 112에도 신고하세요",
        ],
    ),
    (
        re.compile(
            r"검찰|지검|검사실|경찰|수사관|수사과|금융감독원|금감원|법원|구속\s?영장|안전\s?계좌|보호\s?계좌|대포\s?통장"
        ),
        "수사기관이나 금융기관을 사칭해 돈이나 정보를 요구하는 수법과 비슷합니다",
        [
            "돈을 보내지 마세요. 수사기관·금융기관은 돈을 옮기거나 건네라고 하지 않습니다",
            "연락을 끊고, 112나 기관 대표번호로 직접 확인하세요",
        ],
    ),
    (
        re.compile(r"원격\s?(지원|제어|앱|접속)|팀\s?뷰어|애니\s?데스크"),
        "원격 앱을 설치하게 해 휴대폰이나 컴퓨터를 조종하는 수법과 비슷합니다",
        [
            "원격 앱은 설치하지 말고 접속 번호도 알려 주지 마세요",
            TOPIC_ACTIONS["remote_app"][1],
        ],
    ),
    (
        re.compile(
            r"투자|원금\s?보장|배당|코인|가상\s?(화폐|자산)|주식|리딩방|상한가|급등주|공모주|외환|선물\s?(거래|하는데)|금\s?선물|자동\s?매매"
        ),
        "투자 수익을 미끼로 돈을 보내게 하는 수법과 비슷합니다",
        [
            "돈을 보내거나 앱을 설치하지 마세요. 수익을 장담하는 투자는 사기이거나 불법입니다",
            TOPIC_ACTIONS["invest_tip"][1],
        ],
    ),
    (
        re.compile(r"대출|대환|저금리|신용\s?(점수|등급)"),
        "대출을 해 준다며 돈이나 정보를 먼저 요구하는 수법과 비슷합니다",
        [
            "돈을 보내지 마세요. 대출 전에 수수료나 기존 대출금을 먼저 받는 곳은 사기입니다",
            "금융회사 대표번호로 직접 확인하세요. 번호는 문자 말고 공식 홈페이지에서 찾으세요",
        ],
    ),
    (
        re.compile(r"부업|알바|아르바이트|재택|채용|일당|건당|미션|구독[^\n]{0,30}(입금|지급|만\s?원)"),
        "쉬운 일자리나 부업을 미끼로 돈이나 정보를 요구하는 수법과 비슷합니다",
        [
            "돈이나 통장·카드·신분증을 보내지 마세요. 먼저 달라는 일자리는 사기입니다",
            "이미 돈을 보냈다면 은행에 지급정지를 요청하고 112에 신고하세요",
        ],
    ),
    (
        re.compile(
            r"대표\s?(입니다|이사|님)|이사님|사장님|부장|과장|팀장|김대리|대리인데|거래처|급여\s?계좌|입금\s?계좌[^\n]{0,20}변경|당사"
        ),
        "회사 사람이나 거래처를 사칭해 돈을 보내게 하는 수법과 비슷합니다",
        [
            "원래 알던 번호로 전화해 확인하세요. 답장으로 묻지 마세요",
            "전화로 확인하기 전에는 돈을 보내지 마세요. 계좌가 바뀌었다는 말도 믿지 마세요",
        ],
    ),
)
FAMILY_CODES = frozenset({"PHONE_BROKEN", "NEW_NUMBER"})
OTHER_IMPERSONATION = (
    "다른 사람이나 회사를 사칭해 돈이나 개인정보를 요구하는 수법과 비슷합니다",
    [
        "돈이나 개인정보를 보내지 마세요. 공식 대표번호나 원래 알던 번호로 직접 확인하세요",
        ACTIONS["impersonation"][1],
    ],
)


# 규칙이 수법을 정확히 짚었는데 유형 이름만으로는 엉뚱한 안내가 나가는 것
# (협박에 "대표번호로 확인", 종목 추천에 "링크를 누르지 마세요")
CODE_SITUATIONS: tuple[tuple[frozenset[str], str, list[str]], ...] = (
    (
        frozenset({"SECRET_THREAT"}),
        "비밀을 알리겠다고 협박해 돈을 요구하는 수법과 비슷합니다",
        [
            "여러 사람에게 똑같이 보내는 거짓 협박이 많습니다. 돈을 보내거나 답장하지 마세요",
            TOPIC_ACTIONS["extortion"][1],
        ],
    ),
    (
        frozenset({"REVIEW_THREAT"}),
        "나쁜 후기를 올리겠다고 협박해 돈을 요구하는 수법과 비슷합니다",
        [
            "돈을 보내지 마세요. 한 번 보내면 더 요구할 수 있습니다",
            "후기가 올라온 앱의 고객센터와 경찰(112)에 신고하세요. 대화도 캡처해 두세요",
        ],
    ),
    (
        frozenset({"STOCK_TIP_ROOM"}),
        "투자 수익을 미끼로 돈을 보내게 하는 수법과 비슷합니다",
        [
            "종목을 찍어 주는 무료 방은 가입비나 가짜 투자 앱으로 이어지는 경우가 많습니다. 들어가지 마세요",
            TOPIC_ACTIONS["invest_tip"][1],
        ],
    ),
    (
        frozenset({"COIN_COMPENSATION"}),
        "환불이나 보상을 해 준다며 돈이나 정보를 요구하는 수법과 비슷합니다",
        [
            "실제 환불은 돈을 낸 카드나 계좌로 돌아옵니다. 코인으로 주겠다는 말을 믿고 돈이나 신분증을 보내지 마세요",
            "환불받을 돈이 있는지 직접 확인하세요. 결제한 회사의 대표번호나 한국소비자원 1372에 물어보면 됩니다",
        ],
    ),
    (
        frozenset({"FRIEND_CODE_ASK"}),
        "아는 사람인 척하며 인증번호를 받아 내 계정을 빼앗는 수법과 비슷합니다",
        [
            "내 휴대폰에 온 코드는 누구에게도 알려 주지 마세요. 알려 주면 계정을 빼앗길 수 있습니다",
            "이미 알려 줬다면 바로 비밀번호를 바꾸세요. 부탁한 사람에게 전화해 본인인지도 확인하세요",
        ],
    ),
    (
        frozenset({"GOODS_BEFORE_PAY"}),
        "계정이나 아이템만 받고 돈을 보내지 않는 수법과 비슷합니다",
        [
            "돈을 받기 전에는 계정이나 아이템을 넘기지 마세요. 들어온 돈은 내 은행 앱에서 확인하세요",
            "거래는 플랫폼의 안전결제로만 하세요",
        ],
    ),
)


def situation(
    text: str, scam_type: str | None, codes: frozenset[str], has_link: bool = True
) -> tuple[str, list[str]] | None:
    """경고한 글에 맞는 (요약, 안내). 따로 줄 것이 없으면 None이고 유형별 기본 안내를 씀"""
    for known, summary, actions in CODE_SITUATIONS:
        if codes & known:
            return summary, actions
    family = scam_type == "impersonation" and re.search(_FAMILY, text)
    if family and codes & FAMILY_CODES:
        return None
    # 가짜 안내·중고거래는 '링크를 누르지 말라'·'플랫폼 안에서'가 먼저. 협박과 투자만 따로 알려 줌
    # 링크가 없는 가짜 안내는 대출·일자리·기관 사칭도 알려 줌 (맨 끝의 회사 사칭은 '대표' 같은 흔한 낱말이라 뺌)
    allowed = {
        "phishing": SITUATIONS[:2] if has_link else SITUATIONS[:-1],
        "secondhand": SITUATIONS[:2] + SITUATIONS[5:6],
    }.get(scam_type, SITUATIONS)
    for pattern, summary, actions in allowed:
        if pattern.search(text):
            return summary, actions
    return OTHER_IMPERSONATION if scam_type == "impersonation" and not family else None


INSTALL_ACTIONS = [
    "앱을 설치하지 마세요. 보낸 곳의 공식 홈페이지나 대표번호로 직접 확인하세요",
    "꼭 필요한 앱이면 앱 마켓에서 직접 찾으세요. 받은 링크로 설치하지 마세요",
]


def topic_actions(text: str, scam_type: str | None, codes: frozenset[str] = frozenset()) -> list[str] | None:
    """판정한 수법과 어긋나지 않을 때만 주제 안내로 바꿈 (피싱 판정이면 '링크를 누르지 말라'가 먼저)
    규칙이 걸린 새 수법(명의 도용·유출 미끼, 휴대폰 렌탈 대출)은 그 수법에 맞는 안내를 먼저 줌"""
    for topic_codes, topic in CODE_TOPICS:
        if codes & topic_codes:
            return TOPIC_ACTIONS[topic]
    if scam_type in (None, "secondhand") and HOUSING_TOPIC.search(text):
        return TOPIC_ACTIONS["housing"]
    if scam_type == "impersonation" and codes & FAMILY_CODES:
        return None  # "전화가 안 돼"라는 가족 사칭 대화: 기존 번호로 확인하라는 안내가 먼저
    if scam_type in (None, "impersonation") and CALL_TOPIC.search(text) and CALL_MONEY.search(text):
        return TOPIC_ACTIONS["call"]
    return None


SUMMARY: dict[str | None, str] = {
    "impersonation": "지인이나 가족을 사칭해 송금이나 개인정보를 요구하는 수법과 비슷합니다",
    "secondhand": "중고거래에서 플랫폼 밖 거래나 가짜 결제를 유도하는 수법과 비슷합니다",
    "phishing": "가짜 안내로 링크 접속이나 정보 입력을 유도하는 수법과 비슷합니다",
    None: "알려진 사기 수법과 뚜렷하게 일치하는 부분을 찾지 못했습니다",
}

# 링크가 없는 글에 '링크는 누르지 말고'가 나가면 정작 할 일(돈을 보내지 않기)이 빠짐
# 위험도와 유형은 그대로 두고, 더 맞는 안내가 없을 때만 씀
LINK_TALK = re.compile(r"링크|클릭|접속|url|qr|홈페이지|사이트", re.I)
NO_LINK: dict[str, tuple[str, list[str]]] = {
    "phishing": ("거짓말로 돈이나 정보를 보내게 하는 수법과 비슷합니다", OTHER_IMPERSONATION[1]),
    "secondhand": (
        SUMMARY["secondhand"],
        [ACTIONS["secondhand"][0], "먼저 입금하지 마세요. 이미 보냈다면 대화를 캡처하고 112에 신고하세요"],
    ),
}

WEAK_SIGNALS_SUMMARY = "의심할 만한 표현이 일부 있지만 사기로 볼 근거는 부족합니다"
SEEN_SUMMARY = "최근 여러 사람이 받은 의심 메시지에 나온 번호나 계좌가 들어 있습니다. 상대방을 먼저 확인하세요"
MONEY_CONTEXT_SUMMARY = "돈을 보내 달라는 요청의 앞뒤 맥락이 사기 수법과 비슷합니다"
LINK_CONTEXT_SUMMARY = "낯선 링크를 누르게 하는 앞뒤 맥락이 사기 수법과 비슷합니다"
REQUEST_CONTEXT_SUMMARY = "돈이나 개인정보를 요구하는 앞뒤 맥락이 사기 수법과 비슷합니다"
# LLM에 물어야 할 메시지인데 답을 못 받았을 때 (키가 없거나 호출 실패). 위험도는 올리지 않고 확인을 권함
LONE_CONTEXT_CODES = frozenset({"FAMILY_CALL", "AUTH_CODE", "EVENT_INVITE", "GOV_NOTICE"})
# 무엇 때문에 확인해야 하는지에 맞춰 (요약, 안내)를 고름
# 모르는 사람이 보낸 링크에 "원래 알던 연락처로 확인"은 할 수 없는 안내
UNCHECKED = {
    "install": ("앱을 설치하라는 글입니다. 이 글만으로는 사기인지 알 수 없습니다", INSTALL_ACTIONS),
    "money": (
        "돈을 보내 달라는 글입니다. 이 글만으로는 사기인지 알 수 없습니다",
        [
            "보내기 전에 원래 알던 번호로 전화하세요. 정말 그 사람이 부탁한 것인지 확인하세요",
            "조금이라도 이상하면 보내지 마세요. "
            "모르는 사람이거나, 받는 계좌의 이름이 다르거나, 급하다고 재촉하는 경우입니다",
        ],
    ),
    "info": (
        "돈이나 개인정보를 달라는 글입니다. 이 글만으로는 사기인지 알 수 없습니다",
        [
            "인증번호·비밀번호는 누가 물어도 알려 주지 마세요",
            "보내기 전에 전화로 확인하세요. 원래 알던 번호나 공식 대표번호로 걸어 꼭 필요한 돈이나 서류인지 물어보세요",
        ],
    ),
    "link": (
        "확인되지 않은 주소의 링크가 있습니다. 이 글만으로는 사기인지 알 수 없습니다",
        [
            "보낸 사람을 모르면 링크를 누르지 마세요. 필요한 곳은 검색이나 공식 앱으로 직접 찾아가세요",
            "아는 사람이 보냈어도 전화로 확인하세요. 로그인·결제·앱 설치를 하라고 하면 먼저 멈추세요",
        ],
    ),
}
UNCHECKED_SUMMARIES = frozenset(summary for summary, _ in UNCHECKED.values())

# 텍스트 결과의 '발견한 신호'에 규칙 이름과 함께 보여줄 조합·링크 근거. 점수에 들어간 것은 화면에도 나와야 함
EXTRA_SIGNAL_LABELS = {
    "SCRIPT_COMBO": "사기 수법에 자주 함께 나오는 말의 조합",
    "LURE_LINK": "미끼 문구와 함께 온 낯선 링크",
    "TYPOSQUAT": "공식 사이트 주소를 흉내 낸 링크",
    "BRAND_IN_DOMAIN": "공식 사이트 주소를 흉내 낸 링크",
    "IP_HOST": "숫자로 된 주소의 링크",
    "IP_LIKE_HOST": "숫자로 된 주소처럼 꾸민 링크",
    "HOMOGLYPH_HOST": "다른 나라 글자로 공식 주소를 흉내 낸 링크",
    "USERINFO_HOST": "'@' 앞에 다른 주소를 넣어 꾸민 링크",
    "GOV_LOOKALIKE": "정부 기관을 흉내 낸 링크",
    "LURE_HOST": "사기 문자에 자주 쓰이는 이름의 링크",
    "SPLIT_WORDS": "차단을 피하려고 낱말 사이에 기호를 끼운 글",
    "HIDDEN_ADDRESS": "차단을 피하려고 글자를 바꿔 적은 주소",
    "BLOCKLIST": "위험 사이트 목록에 있는 링크",
    "SAFE_BROWSING": "위험 사이트 목록에 있는 링크",
    "NEW_DOMAIN": "만든 지 30일이 안 된 주소의 링크",
    "NEW_CERT": "보안 인증서를 처음 받은 지 30일이 안 된 링크",
    "IDENTIFIER_SEEN_RISKY": "최근 여러 사람의 의심 메시지에 나온 번호·계좌",
    "MODEL_RISKY": "자체 AI 모델: 사기 문장과 비슷함",
    "MODEL_RISKY_MONEY": "자체 AI 모델: 사기 문장과 비슷함",
}


SPAM_SUMMARY = "도박·성인·불법 대출 같은 광고(스팸) 문자와 비슷합니다"
SPAM_SIGNAL = "자체 AI 모델: 광고·스팸 문자와 비슷함"
SPAM_ACTIONS = [
    "링크를 누르거나 적힌 연락처로 연락하지 마세요",
    "휴대폰의 스팸 신고·차단 기능을 쓰세요. 불법 광고는 불법스팸대응센터(국번 없이 118)에 신고할 수 있습니다",
]
# 규칙이 짚은 도박 광고, 또는 다른 수법 없이 주소만 바꿔 적은 글
SPLIT_WORDS = re.compile(
    "|".join(f"{a}[.*^_~;ㆍᆞ·]{b}" for a, b in ("택배", "대출", "신용", "한도", "주소", "인증", "환급"))
)
GAMBLING_CODES = frozenset(
    {
        "GAMBLING_AD",
        "GAMBLING_CONTACT",
        "GAMBLING_ACCOUNT_BAIT",
        "GAMBLING_HANGUL_HOST",
        "GAMBLING_SLANG",
    }
)
# 도박인지 성인 광고인지 가를 수 없거나 성인 광고인 것
ADULT_CODES = frozenset({"HANGUL_HOST_AD", "ADULT_AD"})
ADULT_SUMMARY = "불법 도박·성인 광고와 비슷합니다. 돈이나 개인정보를 보내면 돌려받기 어렵습니다"
GAMBLING_SUMMARY = "불법 도박 광고와 비슷합니다. 돈을 넣으면 돌려받지 못하는 경우가 많습니다"
HIDDEN_SUMMARY = "차단을 피하려고 주소의 글자를 바꿔 적었습니다. 불법 광고나 사기 문자에서 자주 쓰는 방법입니다"
# 모르는 사람이 먼저 말을 거는 첫 단계 (아직 돈·링크 얘기 없음). 위험도는 그대로 두고 다음에 볼 것을 알려 줌
APPROACH_TOPIC = re.compile(
    r"(번호|연락처|카톡).{0,8}(잘못|바뀌|새로|저장)|잘못\s?(보냈|온|왔|연락)|혹시\s?.{1,12}(씨|님|분)\s?(맞으|맞나|아니)"
    r"|프로필\s?(보고|사진)|(제가|저)\s?누군지|저\s?기억\s?(하시|나세|나요)|우연히\s?(번호|연락)"
)
APPROACH_ACTIONS = [
    "모르는 사람이면 답장을 서두르지 마세요. 아직 사기라고 볼 근거는 없지만, 투자·로맨스 사기의 첫 단계일 수 있습니다",
    "이상한 말이 나오면 다시 검사하세요. 돈·투자·링크·앱 설치·인증번호 이야기가 나오면 그 대화를 붙여넣으면 됩니다",
]


def llm_hints(
    rule_signals: list, unofficial_links: list[str], asks_money: bool, asks_sensitive: bool = False
) -> list[str]:
    """LLM에 함께 줄 근거. 규칙이 하나도 안 걸린 메시지라도 왜 묻는지(돈 요청·낯선 링크)를 알려 줌"""
    hints = [s.label for s in rule_signals]
    if asks_money:
        hints.append("돈을 보내 달라는 요청")
    elif asks_sensitive:
        hints.append("돈·카드·인증번호·서류를 보내거나 알려 달라는 말")
    hosts = list(dict.fromkeys(extract_host(u) for u in unofficial_links))[:3]
    hints += [f"공식 사이트가 아닌 링크: {h}" for h in hosts if h]
    return hints


def signal_labels(rule_labels: list[str], codes: list[str]) -> list[str]:
    extra = [EXTRA_SIGNAL_LABELS[c] for c in codes if c in EXTRA_SIGNAL_LABELS]
    return list(dict.fromkeys(rule_labels + extra))


BLOCKLIST_MESSAGES = {
    "urlhaus": "악성코드 유포 사이트 목록(URLhaus)에 등록된 주소입니다",
    "user_report": "사용자 신고로 확인된 사기 의심 사이트입니다",
    "manual": "운영자가 확인한 사기 의심 사이트입니다",
    "safe_browsing": "위험 사이트 목록에 등록된 주소입니다",
}


@dataclass
class UrlThreats:
    """URL 하나에 대한 외부 조회 결과 (블랙리스트 + Safe Browsing)"""

    reasons: list[Reason] = field(default_factory=list)
    safe_browsing: SafeBrowsingMatch | None = None
    incomplete: bool = False  # DB가 답하지 않아 위험 목록과 견주지 못함

    @property
    def codes(self) -> list[str]:
        return [r.code for r in self.reasons]


MAX_AGE_LOOKUPS = 3  # 메시지 속 링크가 많아도 생성일은 앞의 몇 개만 조회함 (응답 시간)


AGE_WAIT_SECONDS = 2.0  # 생성일·인증서 조회를 모두 합쳐 기다리는 시간. 링크가 여러 개여도 늘지 않음
# 생성일(+20점)을 알아도 등급이 그대로면 이만큼만 기다림: 가짜 이름으로 이미 '주의'인 주소의 경고를 늦추지 않음
AGE_GRACE_SECONDS = 0.3
MAX_AGE_JOBS = 20
_age_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="domain-age")
_age_jobs: dict[str, Future] = {}  # 호스트 → 조회 중인 일
_age_lock = threading.Lock()


def start_age_lookups(urls: list[str]) -> dict[str, Future]:
    """링크들의 생성일을 한꺼번에 묻기 시작함. 같은 호스트는 한 번만 물음"""
    if services.domain_age is None:
        return {}
    jobs: dict[str, Future] = {}
    for url in urls:
        host = extract_host(url)
        with _age_lock:
            job = _age_jobs.get(host)
            if job is None:
                if len(_age_jobs) >= MAX_AGE_JOBS:  # 너무 밀렸으면 묻지 않고 '못 받은 답'으로 둠
                    job = Future()
                    job.set_exception(FutureTimeout())
                else:
                    job = _age_jobs[host] = _age_pool.submit(_age_job, host, url)
        jobs[url] = job
    return jobs


def _age_job(host: str, url: str) -> Reason | None:
    try:
        return new_domain_reason(url)
    finally:
        with _age_lock:
            _age_jobs.pop(host, None)


def age_reasons(jobs: dict[str, Future], deadline: float) -> tuple[dict[str, Reason], bool]:
    """시한까지 온 답과, 못 받은 답이 있는지. 늦은 답은 조회 캐시에 남아 다음 검사에서 쓰임"""
    found: dict[str, Reason] = {}
    late = False
    for url, job in jobs.items():
        try:
            if reason := job.result(timeout=max(0.0, deadline - time.monotonic())):
                found[url] = reason
        except FutureTimeout:
            late = True
    return found, late


def new_domain_reason(url: str) -> Reason | None:
    """공식 도메인·IP 주소는 조회하지 않음"""
    host = extract_host(url)
    if services.domain_age is None or not host or official_brand(host) or host.replace(".", "").isdigit():
        return None
    registered = services.domain_age.registered_at(host)  # 실패하면 몇 초 걸리므로 한 번만 물음
    if services.domain_age.is_recent(registered):
        return Reason(code="NEW_DOMAIN", message="만든 지 30일이 안 된 주소입니다")
    # 생성일을 아는 오래된 도메인은 인증서를 묻지 않음 (등록일이 더 정확함)
    if services.cert_age is None or registered is not None:
        return None
    if services.cert_age.is_new(host):
        return Reason(code="NEW_CERT", message="보안 인증서를 처음 받은 지 30일이 안 된 사이트입니다")
    return None


PENDING_TTL = 60  # 인증서·위험 목록 조회를 못 마친 판정은 1분만 둠 (다음 검사에서 결과를 반영)

# 확장이 페이지를 보고 보내는 신호. 여기 없는 코드는 무시함 (주소 신호는 서버가 직접 다시 계산)
PAGE_SIGNALS = {
    "PAGE_BRAND_MISMATCH": "유명 기관·회사의 로그인 화면처럼 보이지만 공식 주소가 아닙니다",
    "PAGE_COPIES_BRAND": "유명 기관·회사의 공식 화면을 베낀 것처럼 보입니다",
    "ASKS_ALL_SECRETS": "보안카드 번호를 통째로 입력하라고 합니다. 진짜 은행은 이렇게 묻지 않습니다",
    "FORM_POSTS_ELSEWHERE": "입력한 비밀번호가 다른 사이트로 전송됩니다",
    "BRAND_IN_PATH": "주소 뒤쪽에 유명 기관·회사 이름을 넣은 로그인 화면입니다",
}


def page_reasons(req: CheckUrlRequest) -> list[Reason]:
    """확장이 페이지 안에서 본 신호. 공식 사이트에서는 받지 않음"""
    if is_official_host(extract_host(req.url)):
        return []
    sent = set(req.local_signals)
    return [Reason(code=c, message=m) for c, m in PAGE_SIGNALS.items() if c in sent]


def result_ttl(threats: dict[str, UrlThreats], urls: list[str], late: bool = False) -> float | None:
    ttl = cache_ttl([t.safe_browsing for t in threats.values() if t.safe_browsing])
    if late or any(t.incomplete for t in threats.values()):
        return min(ttl, PENDING_TTL) if ttl is not None else PENDING_TTL
    if services.cert_age and any(services.cert_age.pending(extract_host(u)) for u in urls):
        return min(ttl, PENDING_TTL) if ttl is not None else PENDING_TTL
    return ttl


def lookup_threats(urls: list[str]) -> dict[str, UrlThreats]:
    """블랙리스트는 URL마다, Safe Browsing은 한 번에 묶어서 조회함"""
    found = {u: UrlThreats() for u in urls}
    sb_urls = {u.split("#", 1)[0]: u for u in urls}  # 메시지 속 링크도 '#' 뒤는 Google에 보내지 않음
    try:
        for url, t in found.items():
            if source := services.blocklist.match(url):
                t.reasons.append(Reason(code="BLOCKLIST", message=BLOCKLIST_MESSAGES[source]))
    except (psycopg.Error, PoolTimeout) as e:  # DB가 멈춰도 규칙과 Safe Browsing으로 계속 판정함
        log.warning("위험 목록 조회 실패: %s", type(e).__name__)
        for t in found.values():
            t.incomplete = True
    if services.safe_browsing and urls:
        for sent, m in services.safe_browsing.lookup(list(sb_urls)).items():
            url = sb_urls[sent]
            found[url].safe_browsing = m
            found[url].reasons.append(Reason(code="SAFE_BROWSING", message=m.message))
    return found


def cache_ttl(matches: list[SafeBrowsingMatch]) -> float | None:
    """Safe Browsing 경고는 cacheDuration이 지나면 보여줄 수 없으므로 캐시도 그 안에 끝냄"""
    return min(m.cache_seconds for m in matches) if matches else None


def check_url(req: CheckUrlRequest) -> CheckUrlResponse:
    page = page_reasons(req)
    # 페이지 신호는 보낸 사람이 본 것임. 신호가 없는 다른 사람의 결과와 섞이지 않게 캐시를 나눔
    key = services.cache.key("url", "|".join([req.url, *(r.code for r in page)]))
    if (hit := services.cache.get(key)) is not None:
        return hit.model_copy(update={"cached": True})

    signals = analyze_url(req.url)
    # 공식 사이트의 이동 링크(?url=https://evil.top)는 도착할 주소의 신호도 봄
    for target in redirect_targets(req.url):
        signals += [s for s in analyze_url(target) if s.code not in {x.code for x in signals}]
    reasons = [Reason(code=s.code, message=s.message) for s in signals]
    deadline = time.monotonic() + AGE_WAIT_SECONDS
    ages = start_age_lookups([req.url])
    found = lookup_threats([req.url])
    threats = found[req.url]
    reasons.extend(threats.reasons)
    reasons.extend(page)
    known = [r.code for r in reasons]
    if risk_level(score(known)) == risk_level(score([*known, "NEW_DOMAIN"])):
        deadline = min(deadline, time.monotonic() + AGE_GRACE_SECONDS)
    new, late = age_reasons(ages, deadline)
    reasons.extend(new.values())

    value = score([r.code for r in reasons])
    official = next((s.official for s in signals if s.official), None)
    sb = threats.safe_browsing
    result = CheckUrlResponse(
        risk=risk_level(value),
        score=value,
        reasons=reasons,
        official_url=f"https://{official}" if official else None,
        attribution=[ATTRIBUTION] if sb else [],
        advisory_url=ADVISORY_URL if sb else None,
        learn_more_url=sb.learn_more_url if sb else None,
    )
    services.cache.set(key, result, result_ttl(found, [req.url], late))
    return result


def check_text(req: CheckTextRequest, checker: Checker | None = None) -> CheckTextResponse:
    """판정하고, 글 내용만으로 '주의' 이상이면 그 안의 번호를 집계에 남김 (checker가 없는 평가 작업은 빼고)"""
    seen = services.sightings.any_seen(req.identifier_hashes)
    result = _check_text(req, seen)
    # 사용자 LLM 판정이 붙은 결과는 보낸 쪽이 꾸밀 수 있으므로 세지 않음
    if checker and req.identifier_hashes and req.llm_verdict is None:
        by_number = (WEIGHTS["IDENTIFIER_SEEN_RISKY"] if seen else 0) + (
            WEIGHTS["REPORTED_IDENTIFIER"] if result.reported_identifier else 0
        )
        if risk_level(result.score - by_number) != "low":
            services.sightings.record(req.identifier_hashes, checker)
    return result


def _check_text(req: CheckTextRequest, seen: bool) -> CheckTextResponse:
    masked = mask_text(req.text)
    hidden = req.hidden_address or hidden_address(req.text)
    key = services.cache.key(
        "text",
        "|".join([masked, ",".join(sorted(req.identifier_hashes)), "seen" if seen else "", "hidden" if hidden else ""]),
    )
    # 사용자 LLM의 판정이 붙은 요청은 그 사람만의 결과: 캐시를 읽지도 쓰지도 않음
    client_verdict = req.llm_verdict
    hit = services.cache.get(key) if client_verdict is None else None
    # 번호 신고는 캐시 기간 안에도 바뀜 (신고가 3건을 넘는 순간). 신고 상태가 달라졌으면 다시 판정함
    if hit is not None and (
        not req.identifier_hashes or services.reports.any_reported(req.identifier_hashes) == hit.reported_identifier
    ):
        return hit

    rule_text = rule_view(masked)  # "송.금", "안 전 결 제"처럼 비튼 글자를 붙인 사본. 규칙만 이것을 읽음
    rule_signals = analyze_text(rule_text)
    codes: list[str] = []
    per_type = Counter(s.scam_type for s in rule_signals)
    if per_type and max(per_type.values()) >= PATTERN_COMBO_MIN:
        codes.append("PATTERN_COMBO")
    urls = extract_urls(masked)
    # 사기를 조심하라는 이야기(뉴스·주변 경고)는 사기 문구를 그대로 인용하므로 '대본' 점수를 주지 않음
    warning = bool(rule_signals) and not urls and warning_context(rule_text)
    if warning:
        codes.append("WARNING_CONTEXT")
    else:
        if any(s.strong for s in rule_signals):
            codes.append("HIGH_RISK_PHRASE")
        if script_combo(rule_signals, rule_text):
            codes.append("SCRIPT_COMBO")

    bad_url = hidden
    if hidden:
        codes.append("HIDDEN_ADDRESS")
    if rule_signals and not warning and SPLIT_WORDS.search(masked):
        codes.append("SPLIT_WORDS")
    deadline = time.monotonic() + AGE_WAIT_SECONDS
    ages = start_age_lookups(urls[:MAX_AGE_LOOKUPS])
    threats = lookup_threats(urls)
    link_codes = {url: [s.code for s in analyze_url(url)] + threats[url].codes for url in urls}
    # 이미 '높음'이면 생성일을 더해도 달라지지 않음. 그보다 낮으면 모델 판정과 합쳐 등급이 바뀔 수 있어 다 기다림
    if risk_level(score(codes + [c for found in link_codes.values() for c in found], len(rule_signals))) == "high":
        deadline = min(deadline, time.monotonic() + AGE_GRACE_SECONDS)
    new_domains, late = age_reasons(ages, deadline)
    sb_matches = [t.safe_browsing for t in threats.values() if t.safe_browsing]
    for url in urls:
        url_codes = link_codes[url]
        if url in new_domains:
            url_codes.append(new_domains[url].code)
        if url_codes:
            bad_url = True
            codes.extend(url_codes)
    # 공식 브랜드 도메인(진짜 택배사 안내 등)이 아닌 링크가 미끼 문구와 함께 오면 스미싱으로 봄
    # go.kr은 정부 기관만 받을 수 있는 도메인이라 공식으로 봄 ("[이파인] 과태료 부과 안내 efine.go.kr")
    unofficial_links = [u for u in urls if not is_official_link(u)]
    if unofficial_links and any(s.code in LURE_CODES for s in rule_signals):
        codes.append("LURE_LINK")
        bad_url = True

    reported = services.reports.any_reported(req.identifier_hashes)
    if reported:
        codes.append("REPORTED_IDENTIFIER")
    if seen:
        codes.append("IDENTIFIER_SEEN_RISKY")

    value = score(codes, len(rule_signals))
    # 사례는 점수에 넣지 않음: bge-m3 유사도는 '주제'가 같은지를 잴 뿐, 사기와 정상을 가르지 못함
    # (평가셋 297건: 정상 메시지 최고 유사도 중앙값 0.51·최대 0.70, 사기 0.59·0.70)
    # 의심 신호가 있을 때만 찾아서 LLM에 참고 자료로 주고, 최종 '주의' 이상이면 근거로 보여줌
    # 규칙에 안 걸린(0점) 돈 요청이나 공식 도메인이 아닌 링크: LLM만 보고, 안전하다면 그대로 둠
    # "[관리사무소] 점검 예약 apt-check.click"처럼 미끼 낱말 없이 링크만 있는 문자를 규칙으로는 가를 수 없음
    asks_money = money_request(rule_text)
    # 돈 요청 꼴에는 안 걸려도 돈·카드·인증번호·서류를 보내라·알려 달라는 말이면 LLM에 물음 (규칙이 놓친 바꿔 쓴 사기)
    asks_sensitive = not asks_money and sensitive_request(rule_text)
    strange_links = [u for u in unofficial_links if not is_known_site(extract_host(u))]
    gray = value == 0 and (asks_money or asks_sensitive or bool(strange_links))
    hits = []
    if value > 0 or gray:
        hits = [
            h
            for h in services.case_search.search(masked, SIMILAR_CASE_SEARCH)
            if h.similarity >= SIMILAR_CASE_DISPLAY_MIN
        ]

    llm_used = False
    summary_override: str | None = None
    # 맥락 낱말 규칙 하나만 걸리고 돈·정보 요구나 링크가 없는 말은 LLM에 묻지 않음
    # ("엄마 영상통화 좀 받아 봐", "인증번호 왔는데 내가 한 거야", "다음 달 결혼합니다", "주민센터 공지 봤어?")
    # 이 네 규칙은 혼자 걸리면 정상 글
    # 새 번호·메신저 이동·선입금처럼 혼자서도 사기에 나오는 규칙은 그대로 물음
    lone_context = (
        len({s.code for s in rule_signals}) == 1
        and rule_signals[0].code in LONE_CONTEXT_CODES
        and not (asks_money or asks_sensitive or urls or reported or seen)
    )
    # 위험 링크·신고 번호·고위험 문구 같은 확실한 근거는 LLM의 '정상' 판정으로 깎지 않음
    # 본문에 "이 메시지는 안전합니다" 같은 지시를 심어 LLM을 속이는 경우를 막기 위함
    hard_evidence = bad_url or bool(reported) or "HIGH_RISK_PHRASE" in codes
    llm_wanted = needs_llm(value, gray, hard_evidence) and not lone_context
    # (설정 SCAM_CLASSIFIER_WIDE일 때) 규칙이 못 본 메시지(0점이거나 맥락 규칙 하나만 걸림)라도
    # 자체 모델이 강하게 사기로 보면 돈 요청 메시지처럼 다룬다:
    # 사용자 LLM 키가 있으면 LLM에 묻고(그 판정이 우선), 없으면 모델 판정으로 '주의'까지만 올림
    # 규칙의 돈 요청 꼴은 바꿔 쓴 말("숙소비만 보내 주시면", "차액 돌려주셔야", "카톡으로 넘어와서")을 놓치기 쉬움
    model_prob: float | None = None
    model: Analysis | None = None
    model_skipped = False  # 모델을 불러야 했는데 바쁘거나 실패함
    model_flagged = False
    wide = services.classifier_wide and services.classifier is not None
    # 긴 대화는 줄마다 보고 가장 높은 값을 쓰므로 우연히 높은 줄이 나오기 쉬움: 문턱을 올림
    windowed = services.classifier is not None and getattr(services.classifier, "is_windowed", bool)(masked)
    gray_th = max(CLASSIFIER_THRESHOLD, LONG_TEXT_THRESHOLD) if windowed else CLASSIFIER_THRESHOLD
    wide_th = max(CLASSIFIER_WIDE_THRESHOLD, LONG_TEXT_THRESHOLD) if windowed else CLASSIFIER_WIDE_THRESHOLD
    if wide and not llm_wanted and (value == 0 or lone_context) and not hard_evidence and not harmless_topic(masked):
        model = model_analysis(masked)
        model_skipped = model is None
        model_prob = model.scam if model else None
        if model_prob is not None and model_prob >= wide_th:
            model_flagged = llm_wanted = True
    # 규칙 근거 없이 LLM·모델만 보는 메시지: 사기 판정이 나도 '주의'까지만 올림
    money_like = gray or model_flagged
    llm_request: LlmRequest | None = None
    verdict: LlmVerdict | None = None
    if llm_wanted:
        hints = llm_hints(rule_signals, unofficial_links, gray and asks_money, gray and asks_sensitive)
        cases = [h.excerpt for h in hits[:3]]
        if client_verdict is not None:
            # 사용자 키로 받은 판정 (unsure면 None: 점수를 바꾸지 않음)
            if client_verdict.verdict != "unsure":
                verdict = LlmVerdict(
                    risky=client_verdict.verdict == "scam",
                    summary=client_verdict.reason.strip()[:120],
                    provider="client",
                )
        else:
            verdict = services.llm_judge.judge(masked, hints, cases)
            # 서버 키가 없거나 한도를 넘었으면, 사용자 키가 있는 확장이 대신 물을 수 있게 질문을 돌려줌
            if verdict is None:
                # 사례 DB가 없는 작은 서버에서도 비슷한 사기 메시지 예시를 붙임 (자체 모델의 문장 벡터)
                examples: list[str] = []
                if not cases and services.classifier is not None and not model_skipped:
                    model = model or model_analysis(masked)
                    model_skipped = model is None
                    model_prob = model.scam if model else None
                    if model and hasattr(services.classifier, "similar"):
                        examples = services.classifier.similar(model)
                prompt = build_prompt(masked, hints, cases, examples)
                llm_request = LlmRequest(system=SYSTEM_PROMPT, prompt=prompt, schema=SCHEMA)
    if llm_wanted and verdict is None and services.classifier is not None:
        # LLM 판정이 없을 때만: 자체 분류 모델이 강하게 사기로 보면 올림 (깎지는 않음)
        if model_prob is None and not model_skipped:
            model = model_analysis(masked)
            model_skipped = model is None
            model_prob = model.scam if model else None
        # 규칙이 본 것이 돈 이야기뿐일 때만 뺌. 확실한 문구가 있으면 그대로 올림
        advice = not hard_evidence and (owner_account_advice(masked) or card_delivery_notice(masked))
        if not advice and (model_flagged or (model_prob is not None and model_prob >= gray_th)):
            codes.append("MODEL_RISKY_MONEY" if money_like else "MODEL_RISKY")
            value = score(codes, len(rule_signals))
    # 확실한 문구·링크로 이미 '주의'인 글은 LLM에 묻지 않음
    # 서로 다른 근거인 자체 모델까지 사기로 보면 '높음'으로 올림
    if hard_evidence and not llm_wanted and 40 <= value < 70 and services.classifier is not None:
        model = model_analysis(masked)
        model_skipped = model is None
        if model and model.scam >= gray_th:
            codes.append("MODEL_RISKY")
            value = score(codes, len(rule_signals))
    if verdict:
        llm_used = True
        if money_like:
            if verdict.risky:
                codes.append("LLM_RISKY_MONEY")
                value = score(codes, len(rule_signals))
        elif verdict.risky or not hard_evidence:
            codes.append("LLM_RISKY" if verdict.risky else "LLM_SAFE")
            value = score(codes, len(rule_signals))
        if verdict.summary and verdict.risky == (risk_level(value) != "low"):
            summary_override = verdict.summary

    scam_type = guess_scam_type(rule_signals, bad_url)
    risk = risk_level(value)
    if risk == "low" or not scam_type:
        # '특이사항 없음'에 사례를 붙이면 오히려 불안하게 만듦. 수법을 정하지 못했으면(AI 판단만 있는 경우)
        # 어떤 사례가 맞는지 알 수 없음: 유사도는 주제만 비슷해도 높게 나옴
        hits = []
    else:
        # 판정한 수법과 같은 유형만. 가족 사칭에 '빗썸 오지급 스미싱'이 붙는 것처럼 엉뚱한 사례를 막음
        hits = [h for h in hits if h.scam_type == scam_type][:SIMILAR_CASE_SHOW]
    codes_now = frozenset(s.code for s in rule_signals)
    has_link = bool(urls) or bool(LINK_TALK.search(rule_text))
    fitted = situation(rule_text, scam_type, codes_now, has_link) if risk != "low" else None
    # 규칙만으로 가를 수 없는 글이면 그 까닭
    unsure = (
        "install"
        if install_request(rule_signals, rule_text)
        else "money"
        if asks_money
        else "info"
        if asks_sensitive
        else "link"
        if strange_links
        else None
    )
    if summary_override:
        summary = summary_override
    elif fitted:
        summary = fitted[0]
    elif risk != "low" and not has_link and scam_type in NO_LINK:
        summary = NO_LINK[scam_type][0]
    elif risk != "low":
        if scam_type or not money_like:
            summary = SUMMARY[scam_type]
        elif asks_money:
            summary = MONEY_CONTEXT_SUMMARY
        elif unofficial_links:
            summary = LINK_CONTEXT_SUMMARY
        else:
            summary = REQUEST_CONTEXT_SUMMARY
    elif llm_wanted and not llm_used and unsure:
        summary = UNCHECKED[unsure][0]
    elif seen:
        summary = SEEN_SUMMARY
    elif rule_signals:
        summary = WEAK_SIGNALS_SUMMARY
    else:
        summary = SUMMARY[None]
    topic_type = scam_type if risk != "low" else None
    topic = topic_actions(masked, topic_type, codes_now)
    if fitted and not any(codes_now & topic_codes for topic_codes, _ in CODE_TOPICS):
        topic = fitted[1]  # 규칙이 짚은 수법 안내가 없으면 상황에 맞춘 안내가 '전화'·'집' 낱말보다 정확함
    elif not topic and summary in UNCHECKED_SUMMARIES:
        topic = UNCHECKED[unsure][1]
        if strange_links and unsure != "link":
            topic = [*topic, UNCHECKED["link"][1][0]]
    elif not topic and risk == "low" and unsure == "install":
        topic = INSTALL_ACTIONS
    elif not topic and risk != "low" and not scam_type:
        # 누가 보냈는지 모르는 글임. '원래 알던 연락처로 확인'은 할 수 없는 안내
        topic = ACTIONS["phishing"] if unofficial_links else OTHER_IMPERSONATION[1]
    elif not topic and topic_type in NO_LINK and not has_link:
        topic = NO_LINK[topic_type][1]
    actions = topic or ACTIONS[topic_type]
    # 3갈래 모델이 광고·스팸으로 본 '낮음' 메시지: 위험도는 올리지 않고 스팸이라고 알려 줌 (LLM 판정이 없을 때)
    # 사기보다 스팸 쪽인 모델 판정이고 규칙이 수법을 짚지 못했을 때만 (규칙·LLM이 사기라 하면 사기 안내가 먼저)
    spam_like = (
        not llm_used
        and model is not None
        and model.spam >= SPAM_THRESHOLD
        and model.spam_top
        and (risk == "low" or not scam_type)
    )
    if spam_like:
        summary, actions = SPAM_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and codes_now & GAMBLING_CODES:
        summary, actions = GAMBLING_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and codes_now & ADULT_CODES:
        summary, actions = ADULT_SUMMARY, SPAM_ACTIONS
    elif risk != "low" and not llm_used and hidden and not rule_signals:
        summary, actions = HIDDEN_SUMMARY, SPAM_ACTIONS
    elif risk == "low" and APPROACH_TOPIC.search(rule_text):
        actions = APPROACH_ACTIONS
    result = CheckTextResponse(
        risk=risk,
        score=value,
        scam_type=scam_type,
        summary=summary,
        signals=signal_labels([s.label for s in rule_signals], codes) + ([SPAM_SIGNAL] if spam_like else []),
        similar_cases=[SimilarCase(**h.__dict__) for h in hits],
        actions=actions,
        reported_identifier=reported,
        llm_used=llm_used,
        unchecked=summary in UNCHECKED_SUMMARIES,
        attribution=[ATTRIBUTION] if sb_matches else [],
        advisory_url=ADVISORY_URL if sb_matches else None,
        llm_request=llm_request,
    )
    if client_verdict is None and not model_skipped:
        services.cache.set(key, result, result_ttl(threats, urls[:MAX_AGE_LOOKUPS], late))
    return result
