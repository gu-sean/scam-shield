"""개인정보 마스킹. 확장에서 먼저 가리지만, 외부 LLM으로 보내기 전에 서버에서 한 번 더 적용한다.

한국어는 숫자 바로 뒤에 조사가 붙으므로(010-1234-5678로) \\b 대신 숫자 경계 전후 탐색을 쓴다.
"""

import hashlib
import re
import unicodedata

_ND = r"(?<!\d)"  # 앞이 숫자가 아님
_NA = r"(?!\d)"  # 뒤가 숫자가 아님

_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("rrn", re.compile(_ND + r"\d{6}-?[1-4]\d{6}" + _NA)),  # 주민등록번호
    # 구분자로 '-', 공백, '.'을 모두 받는다 (010.1234.5678처럼 점으로 쓰는 경우도 많다)
    ("card", re.compile(_ND + r"(?:\d{4}[- .]?){3}\d{4}" + _NA)),
    ("phone", re.compile(_ND + r"(01[016789])[- .]?(\d{3,4})[- .]?(\d{4})" + _NA)),
    ("account", re.compile(_ND + r"(?:\d{2,6}-\d{2,6}-\d{2,8}(?:-\d{1,3})?|\d{11,14})" + _NA)),
    # 주소 안("://" 뒤)의 '@'는 메일이 아니라 꾸민 링크일 수 있다(https://www.naver.com@evil.top): 가리지 않는다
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


# 전각 숫자(０１０)·보이지 않는 문자(zero-width)로 번호를 쪼개도 가리도록 먼저 정리한다. 확장의 cleanText와 같다
_INVISIBLE = re.compile(r"[\u00ad\u200b-\u200f\u2060\ufeff]")


def clean_text(text: str) -> str:
    return _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))


def mask_text(text: str) -> str:
    text = clean_text(text)
    for kind, pattern in _PATTERNS:
        text = pattern.sub(lambda m, k=kind: _mask(k, m), text)
    return text


def hash_identifier(value: str) -> str:
    """계좌·전화번호는 숫자만 남겨 해시한다. 확장과 같은 방식이어야 조회가 맞는다."""
    digits = re.sub(r"\D", "", value)
    return hashlib.sha256(digits.encode()).hexdigest()
