"""메시지·게시글 텍스트에서 사기 수법의 전형적인 문구와 주소를 찾음"""

import re

from app.detection.domain import extract_host, is_official_host, redirect_targets
from app.detection.rules import RULES
from app.detection.rules.base import _TLDS, TextSignal

# 한국어는 주소 바로 뒤에 조사·괄호가 붙는다("홈택스(www.hometax.go.kr)에서"). 한글·괄호에서 주소를 끊음
_URL_TAIL = r"[^\s<>\"'()\[\]가-힣ㄱ-ㅎㅏ-ㅣ]"
# 라틴 글자처럼 보이는 그리스·키릴 글자. 이것을 섞은 주소(kаkаobank.com)도 한 덩어리로 읽음
_LOOKALIKE = "Ͱ-ϿЀ-ӿ"
URL_PATTERN = re.compile(
    rf"(?:https?://|www\.){_URL_TAIL}+"
    # .at은 "look.at"처럼 흔한 낱말이라 최상위 도메인 목록에 넣지 않고 단축 주소만 읽음
    rf"|(?<![a-z0-9.@-])shorturl\.at/{_URL_TAIL}+"
    rf"|(?<![a-z0-9.@{_LOOKALIKE}-])[a-z0-9{_LOOKALIKE}-]+(?:\.[a-z0-9{_LOOKALIKE}-]+)*\.(?:{_TLDS})(?![a-z0-9-])"
    rf"(?:/{_URL_TAIL}*)?"
    # 한글 이름만으로 된 주소(네이버.com/login). 앞이 띄어쓰기·줄 처음이고 뒤에 경로가 있을 때만:
    # "네이버.com에서 확인"은 naver.com을 한글로 쓴 말이고, "공식홈페이지naver.com"은 naver.com으로 둠
    rf"|(?<![\w.@-])[가-힣]{{2,}}\.(?:{_TLDS})/{_URL_TAIL}+",
    re.I,
)


# 카드사·은행의 실제 대표번호. 진짜 승인 문자는 "본인이 아니면 1588-1688로 연락"처럼 쓰고, 이 번호는 걸어도 진짜 회사로 감
# 그래서 문자에 연락처가 이 번호들뿐이고 링크가 없으면 '본인이 아니면 연락하라'는 미끼로 세지 않음
# 확인한 곳: 은행은 한국은행 외국환은행 목록(bok.or.kr)과 하나은행 사이트, KB국민카드는 kbcard.com 고객센터 페이지.
# 신한·현대·삼성·롯데·우리·하나·BC·NH농협카드는 공식 페이지가 아닌 여러 안내 글에서 서로 일치한 번호
OFFICIAL_NUMBERS = frozenset(
    {
        # 은행: 국민, 신한, 우리, 하나, NH농협
        "15889999", "15999999", "16449999", "15998000", "15885000", "15995000", "15881111", "15991111",
        "15882100", "15442100",
        # 카드: KB국민, 신한, 현대, 삼성, 롯데, 우리, 하나, BC, NH농협
        "15881688", "15447000", "15445000", "15776000", "15888700", "15888100", "15889955", "18001111",
        "15884000", "15664000", "16444000",
    }
)  # fmt: skip
_CONTACT_NUMBER = re.compile(
    r"(?<![\d-])(1[5-8]\d{2})[- .]?(\d{4})(?![\d-])"  # 대표번호 15xx·16xx·18xx
    r"|(?<![\d-])0\d{1,2}[- .]?[\d*]{3,4}[- .]?[\d*]{4}(?![\d])|(?<![\d-])0\d{1,2}-?\*{4,}"  # 일반·휴대폰·가린 번호
)
_CALLBACK_CODES = frozenset({"CALLBACK_LURE", "REVERSE_HOOK"})
# 링크가 모두 공식 주소면 세지 않는 규칙
_LINK_CODES = frozenset(
    {
        "EXCHANGE_SECURITY_LINK",
        "ADULT_AD",
        "REFUND_LINK",
        "SENDER_LINK",
        "LOGIN_BLOCK_LURE",
        "LOAN_LINK_AD",
        "LOAN_PRESELECTED",
        "NOTICE_VIEW_LINK",
        "PARCEL_ADDRESS_LURE",
    }
)


def _only_official_contact(text: str) -> bool:
    found = list(_CONTACT_NUMBER.finditer(text))
    if not found or URL_PATTERN.search(text):
        return False
    return all(m.group(1) and m.group(1) + m.group(2) in OFFICIAL_NUMBERS for m in found)


def _only_official_links(text: str) -> bool:
    hosts = [extract_host(u) for u in extract_urls(text)]
    return bool(hosts) and all(is_official_host(h) for h in hosts)


# 카카오톡에서 복사하면 줄마다 붙는 이름표: "[김민수] [오후 3:12] ", "2026년 12월 8일 오후 2:11, 딸 : ". 줄을 이을 때 함께 지움
_LINE_BREAK = re.compile(
    r"\s*\n\s*(?:\[[^\]\n]{1,30}\] ?\[(?:오전|오후) ?\d{1,2}:\d{2}\] ?"
    r"|\d{4}(?:년|\.) ?\d{1,2}(?:월|\.) ?\d{1,2}(?:일|\.)? (?:오전|오후) ?\d{1,2}:\d{2}, ?[^:\n]{1,30} : ?)?"
)


def analyze_text(text: str) -> list[TextSignal]:
    # 규칙은 한 줄 안에서만 낱말을 이음. 캡처에서 읽은 글이나 짧게 나눠 보낸 말은 한 문장이 여러 줄이라, 줄을 이은 글도 함께 봄
    views = [text, _LINE_BREAK.sub(" ", text)] if "\n" in text.strip() else [text]
    signals = [
        TextSignal(r.code, r.scam_type, r.label, r.strong) for r in RULES if any(r.pattern.search(v) for v in views)
    ]
    if any(s.code in _CALLBACK_CODES for s in signals) and _only_official_contact(text):
        signals = [s for s in signals if s.code not in _CALLBACK_CODES]
    if any(s.code in _LINK_CODES for s in signals) and _only_official_links(text):
        signals = [s for s in signals if s.code not in _LINK_CODES]
    return signals


# 링크 검사를 피하려고 점을 바꿔 쓴 주소: "parcel-kr[.]top", "(.)", "[dot]", "。", "parcel-kr . top", "parcel-kr 점 top".
# 띄어 쓴 점·'점'은 앞이 영문을 낀 세 글자 이상이고 뒤가 최상위 도메인일 때만 붙임 ("3 점 co", "ok . me"는 아님). "it. me too"처럼 마침표 뒤에만 띈 문장은 건드리지 않음
_DEFANG = re.compile(r"\s?(?:\[\.\]|\(\.\)|\{\.\}|\[dot\]|\(dot\)|。)\s?", re.I)
_SPACED_DOT = re.compile(
    rf"(?<![a-z0-9-])((?=[a-z0-9-]*[a-z])[a-z0-9-]{{3,}})(?:\s+\.\s*|\s+점\s+)((?:{_TLDS})(?![a-z0-9-]))", re.I
)


# 한 글자씩 띄어 쓴 주소("c j - a d d r . t o p"): 영문·숫자·점·줄표가 한 칸씩 여섯 글자 넘게 이어지면 붙임
# 붙인 결과가 주소 꼴이 아니면 URL_PATTERN이 찾지 않으니 다른 글에는 영향이 없음
_SPACED_ASCII = re.compile(r"(?<![a-z0-9.-])[a-z0-9.-](?: [a-z0-9.-]){5,}(?![a-z0-9.-])", re.I)


def _refang(text: str) -> str:
    text = _SPACED_ASCII.sub(lambda m: m.group(0).replace(" ", ""), text)
    return _SPACED_DOT.sub(r"\1.\2", _DEFANG.sub(".", text))


def extract_urls(text: str) -> list[str]:
    urls = [m.group(0).rstrip(".,)") for m in URL_PATTERN.finditer(_refang(text))]
    # 공식 사이트의 이동 링크(?url=https://evil.top)는 안에 든 주소도 따로 링크로 봄
    inner = [t for u in urls for t in redirect_targets(u)]
    return list(dict.fromkeys(urls + inner))


def guess_scam_type(signals: list[TextSignal], has_bad_url: bool) -> str | None:
    if not signals:
        return "phishing" if has_bad_url else None
    counts: dict[str, int] = {}
    for s in signals:
        counts[s.scam_type] = counts.get(s.scam_type, 0) + 1
    return max(counts, key=lambda k: counts[k])
