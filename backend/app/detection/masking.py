"""개인정보 마스킹. 확장에서 먼저 가리지만, 외부 LLM으로 보내기 전에 서버에서 한 번 더 적용함

한국어는 숫자 바로 뒤에 조사가 붙으므로(010-1234-5678로) \\b 대신 숫자 경계 전후 탐색을 씀
"""

import hashlib
import re
import unicodedata

_ND = r"(?<!\d)"  # 앞이 숫자가 아님
_NA = r"(?!\d)"  # 뒤가 숫자가 아님

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rrn", re.compile(_ND + r"\d{6}-?[1-4]\d{6}" + _NA)),  # 주민등록번호
    # 구분자로 '-', 공백, '.'을 모두 받음 (010.1234.5678처럼 점으로 쓰는 경우도 많음)
    ("card", re.compile(_ND + r"(?:\d{4}[- .]?){3}\d{4}" + _NA)),
    ("phone", re.compile(_ND + r"(01[016789])[- .]?(\d{3,4})[- .]?(\d{4})" + _NA)),
    ("account", re.compile(_ND + r"(?:\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,3})?|\d{11,14})" + _NA)),
    # 주소 안("://" 뒤)의 '@'는 메일이 아니라 꾸민 링크일 수 있다(https://www.naver.com@evil.top): 가리지 않음
    ("email", re.compile(r"(?<![\w.%+/-])([A-Za-z0-9])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})")),
)


def _mask(kind: str, m: re.Match[str]) -> str:
    match kind:
        case "phone":
            return f"{m.group(1)}-****-{m.group(3)}"
        case "email":
            return f"{m.group(1)}***@{m.group(2)}"
        case "account":
            return m.group(0)[:3] + "*" * 6
        case _:
            return "*" * 6


# 전각 숫자(０１０)·보이지 않는 문자(zero-width)로 번호를 쪼개도 가리도록 먼저 정리함. 확장의 cleanText와 같음
_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u2060\ufeff]")


# 글자를 바꿔 적은 주소: "ⓐkko②.com", "Tⓕ-12.COM". 필터를 피하려는 수법이고 정상 글에서는 거의 쓰지 않음
# 아래 clean_text가 보통 글자로 바꾸므로 그 전에 봄. 확장은 hidden_address로 따로 알림
_ODD = "\u2460-\u24ff\u2776-\u2793\U0001f130-\U0001f189\U0001d400-\U0001d7ff"
_ODD_HOST = re.compile(
    rf"(?<![a-z0-9*\-.{_ODD}])(?:[a-z0-9*\-{_ODD}]{{1,63}}\.){{1,5}}([a-z{_ODD}]{{2,8}})(?![a-z0-9])", re.I
)
_ODD_CHAR = re.compile(f"[{_ODD}]")
_ODD_TLD = frozenset("com net org kr co io me cc to xyz top shop site info online link click live vip club biz".split())


def hidden_address(text: str) -> bool:
    for m in _ODD_HOST.finditer(text):
        host = re.sub(r"^[\u2460-\u249b\u2776-\u2793]+", "", m.group(0))  # "①naver.com"은 줄 번호가 붙은 것
        if _ODD_CHAR.search(host) and unicodedata.normalize("NFKC", m.group(1)).lower() in _ODD_TLD:
            return True
    return False


# 줄 번호가 붙은 주소("①naver.com"). 그대로 바꾸면 "1naver.com"이 되어 네이버를 흉내 낸 주소로 보임
_NUMBERED = re.compile(r"(?<!\S)([\u2460-\u249b\u2776-\u2793])(?=[a-z])", re.I)


def clean_text(text: str) -> str:
    text = _NUMBERED.sub(r"\1 ", text)
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def mask_text(text: str) -> str:
    text = clean_text(text)
    for kind, pattern in _PATTERNS:
        text = pattern.sub(lambda m, k=kind: _mask(k, m), text)
    return text


def hash_identifier(value: str) -> str:
    """계좌·전화번호는 숫자만 남겨 해시함. 확장과 같은 방식이어야 조회가 맞음"""
    digits = re.sub(r"\D", "", value)
    return hashlib.sha256(digits.encode()).hexdigest()
