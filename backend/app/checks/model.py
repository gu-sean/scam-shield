"""자체 AI 모델 실행과, 모델이 자주 틀리는 정상 글 가리기"""

import logging
import re
import threading
import time

from app import services
from app.ai.classifier import Analysis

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
