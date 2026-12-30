"""규칙의 꼴과 여러 규칙이 함께 쓰는 낱말"""

import re
from dataclasses import dataclass

# 스킴 없이 쓴 주소도 잡음. 스미싱에 자주 쓰이는 최상위 도메인과 단축 주소(bit.ly, han.gl 등)를 포함함
# 주소 바로 뒤에 조사가 붙는 경우("naver.com에서")가 많아 \b 대신 영문·숫자가 이어지지 않는지만 봄
_TLDS = (
    "com|net|org|kr|co|io|me|im|ly|gl|cc|to|do|ws|us|xyz|top|shop|site|info|online|help|link|click|live|life|app|dev|"
    "store|club|vip|biz|pro|asia|cn|ru|buzz|sbs|cfd|icu|fun|work|win|bond|rest|lat|page|today|services|support|"
    "money|cash|loan|finance|delivery|express|space|website|tech|news|best|mobi|center|gift"
)


@dataclass(frozen=True)
class TextRule:
    code: str
    scam_type: str  # impersonation | secondhand | phishing
    label: str  # 사용자에게 보여줄 짧은 이름
    pattern: re.Pattern[str]
    # 정상 기관·거래에서는 거의 쓰지 않는 문구. 하나만 나와도 '주의'가 되도록 HIGH_RISK_PHRASE 점수를 더함
    strong: bool = False


def _r(p: str) -> re.Pattern[str]:
    return re.compile(p, re.I)


@dataclass(frozen=True)
class TextSignal:
    code: str
    scam_type: str
    label: str
    strong: bool = False


# 한글.com 주소를 내건 광고에 나오는 말. 서로 다른 두 가지가 있어야 봄 ("우리 가게는 맛있는빵집.com"은 아님)
_HOST_AD_WORDS = (
    r"모실\s?[게께]|모시\s?겠|모십니다|관리해?\s?드|오빠|쿠\s?[폰뽄]|체험\s?머니|선\s?물\s?도\s?착|입력\s?(?:한다|시)|가입|환급|추천|증정|지급|정상화"
    r"|혜택|화끈|누리세요|성인|일탈|스포|게임|겜|카지노|접속|블랙|처음|배팅|[에애]볼|환영|무료|만족하|즐거운|돌아\s?[왔온]|국외|해외|노출|환전|정직하게"
)

# 문자로 오는 알림·광고 꼴의 사기. 진짜와 문구가 비슷해서 낱말 하나가 아니라 '알림 꼴 + 가짜라는 근거'를 함께 봄
# 근거: 가린 일반 전화번호(진짜 은행·카드사는 대표번호나 앱을 안내함. 080은 수신거부 번호), 링크, 있을 수 없는 조건
_PHONE = r"(?<![\d-])(?:01\d-\*{4}-\d{4}|0(?!80)\d{1,2}-?\*{4,})"
_LINK = r"(?:https?://|www\.|(?<![\w.@-])[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:" + _TLDS + r"|at)(?![a-z0-9-]))"
_LOAN = r"(?:대\s?출|저\s?금리|담보|무\s?보증|보증\s?(?:대|상품|료)|자금|채무|대환|무이자(?!\s?할부)|(?:연|금리)\s?\d[\d.]{0,5}\s?%|서민\s?(?:금융\s?)?지원|한도)"
_BANK = r"(?:은행|금융|캐피탈|저축|뱅크|농협|금고|기금|보증재단|여신|ok저축|kb|nh)"
_CALL_BACK = r"(?:수신\s?번호|문자\s?번호)\s?(?:로)?\s?전화[\s\S]{0,20}1\s?번|ars[\s\S]{0,40}1\s?번"
_COURIER = r"(?:(?:cj\s?)?대한\s?통운|cj\s?택배|우체국\s?(?:택배)?|한진\s?택배|로젠\s?택배|롯데\s?택배|농협\s?택배)"
