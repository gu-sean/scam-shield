"""URL에서 사칭 도메인(유사 도메인, 브랜드명 끼워 넣기)을 찾는다. 1단계 로컬 규칙과 같은 로직."""

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

from app.detection.brands import BRANDS, Brand

# 2단계 공개 접미사 중 국내에서 자주 쓰는 것만 둔다. 운영 시 Public Suffix List로 교체.
_TWO_LEVEL_SUFFIXES = {
    "co.kr",
    "or.kr",
    "go.kr",
    "ac.kr",
    "ne.kr",
    "re.kr",
    "pe.kr",
    "ms.kr",
    "co.uk",
    "com.cn",
    "co.jp",
}

# 눈으로 헷갈리기 쉬운 문자 치환
_HOMOGLYPHS = (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("3", "e"), ("5", "s"), ("4", "a"))


# 라틴 글자와 똑같이 보이는 키릴·그리스 글자 (nаver.com의 'а'는 키릴 문자다). 브라우저는 xn--로 바꿔 보여 주기도 한다
_CONFUSABLES = str.maketrans(
    {
        "а": "a",
        "е": "e",
        "о": "o",
        "р": "p",
        "с": "c",
        "у": "y",
        "х": "x",
        "і": "i",
        "ј": "j",
        "ѕ": "s",
        "ԁ": "d",
        "һ": "h",
        "ӏ": "l",
        "ԛ": "q",
        "ԝ": "w",
        "к": "k",
        "м": "m",
        "н": "h",
        "т": "t",
        "в": "b",
        "ο": "o",
        "α": "a",
        "ν": "v",
        "ρ": "p",
        "ε": "e",
        "ι": "i",
        "κ": "k",
        "τ": "t",
        "υ": "u",
        "χ": "x",
        "ı": "i",
        "ɡ": "g",
        "ⅼ": "l",
    }
)
_HANGUL_NAME = re.compile(r"^[가-힣]{2,}$")


def _unicode_host(host: str) -> str:
    """xn--로 바꾼 라벨을 원래 글자로 되돌린다."""
    labels = []
    for label in host.split("."):
        if label.startswith("xn--"):
            try:
                label = label.encode("ascii").decode("idna")
            except UnicodeError:
                pass
        labels.append(label)
    return ".".join(labels)


def _lookalike_letters(host: str) -> list["DomainSignal"]:
    """다른 나라 글자로 브랜드 이름을 흉내 낸 주소(nаver.com, xn--kkobank-2fgb.com)
    와 한글 브랜드 이름 주소(카카오뱅크.com)."""
    shown = _unicode_host(host)
    if shown.isascii():
        return []
    skeleton = shown.translate(_CONFUSABLES)
    labels = skeleton.split(".")
    for brand in BRANDS:
        official = brand.official_domains[0]
        if skeleton.isascii() and (
            is_official(skeleton, brand) or any(k in label for k in brand.keywords for label in labels)
        ):
            return [DomainSignal("HOMOGLYPH_HOST", f"다른 나라 글자로 '{official}'을 흉내 낸 주소입니다", brand)]
        name = brand.name.replace(" ", "")
        if _HANGUL_NAME.match(name) and any(name in label for label in labels):
            return [
                DomainSignal(
                    "BRAND_IN_DOMAIN", f"'{brand.name}' 이름이 들어 있지만 공식 도메인({official})이 아닙니다", brand
                )
            ]
    return []


@dataclass(frozen=True)
class DomainSignal:
    code: str  # TYPOSQUAT | BRAND_IN_DOMAIN | IP_HOST | IP_LIKE_HOST | GOV_LOOKALIKE | USERINFO_HOST | HOMOGLYPH_HOST
    message: str
    brand: Brand | None = None


def extract_host(url: str) -> str:
    """스킴이 없는 입력도 받아서 소문자 호스트를 돌려준다."""
    if "://" not in url:
        url = "http://" + url
    host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    return host.removeprefix("www.")


def registrable_domain(host: str) -> str:
    labels = host.split(".")
    if len(labels) >= 3 and ".".join(labels[-2:]) in _TWO_LEVEL_SUFFIXES:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def is_official(host: str, brand: Brand) -> bool:
    return any(host == d or host.endswith("." + d) for d in brand.official_domains)


def official_brand(host: str) -> Brand | None:
    return next((b for b in BRANDS if is_official(host, b)), None)


def _normalize(label: str) -> str:
    for src, dst in _HOMOGLYPHS:
        label = label.replace(src, dst)
    return label


def edit_distance(a: str, b: str) -> int:
    """인접 문자 뒤바뀜(naevr)도 1로 세는 편집 거리 (optimal string alignment)."""
    rows = [list(range(len(b) + 1))]
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            row[j] = min(rows[i - 1][j] + 1, row[j - 1] + 1, rows[i - 1][j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], rows[i - 2][j - 2] + 1)
        rows.append(row)
    return rows[-1][-1]


def _max_distance(keyword: str) -> int:
    """4글자 이하 키워드는 한 글자만 달라도 흔한 영어 단어가 된다(toss → boss, loss). 그래서 철자 변형만 본다.

    7글자까지는 한 글자 차이만 본다. 두 글자를 허용하면 진짜 사이트가 걸린다
    (joongang.co.kr → joongna, hani.co.kr → hanjin, kcar.com → kbcard). 실제 사칭 도메인은 대개 한 글자 차이다.
    """
    if len(keyword) <= 4:
        return 0
    return 1 if len(keyword) <= 7 else 2


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _ip_like_prefix(host: str) -> bool:
    """192.168.0.1.ip-verify.net처럼 앞 네 칸을 IP 주소로 채워 사설 IP·공유기 주소로 보이게 만든 호스트."""
    labels = host.split(".")
    return len(labels) > 4 and all(x.isdigit() and int(x) <= 255 for x in labels[:4])


# 한국 정부 기관은 go.kr만 쓴다. "police-kr.online", "nts-korea.top", "gov-kr.site"처럼 '한국'과 기관 이름을 붙이고도
# .kr이 아닌 주소는 기관을 흉내 낸 것이다. 'police'만으로는 보지 않는다 (met.police.uk 같은 다른 나라 경찰)
_GOV_WORDS = frozenset(
    {
        "police",
        "gov",
        "govt",
        "government",
        "court",
        "scourt",
        "spo",
        "prosecutor",
        "nts",
        "minwon",
        "gov24",
        "fss",
        "fsc",
        "moj",
    }
)
_KOREA_WORDS = frozenset({"kr", "korea", "korean"})


def _gov_lookalike(host: str) -> bool:
    if host.endswith(".kr"):
        return False
    words = {w for label in host.split(".")[:-1] for w in label.split("-")}
    return bool(words & _GOV_WORDS) and bool(words & _KOREA_WORDS)


# 누구나 아무 주소로 만들 수 있는 단축 주소. 회사가 운영해도(naver.me, me2.do는 네이버, kko.to는 카카오)
# 메시지 안에서는 공식 링크로 치지 않는다: 미끼 문자에 붙으면 어디로 갈지 모른다
PUBLIC_SHORTENERS = frozenset(
    {
        "naver.me",
        "me2.do",
        "kko.to",
        "bit.ly",
        "han.gl",
        "url.kr",
        "vo.la",
        "buly.kr",
        "t.co",
        "tinyurl.com",
        "is.gd",
        "ow.ly",
        "goo.gl",
        "c11.kr",
        "shorturl.at",
        "rb.gy",
        "cutt.ly",
        "tiny.cc",
        "lrl.kr",
        "zrr.kr",
    }
)


def is_shortener(host: str) -> bool:
    return host in PUBLIC_SHORTENERS


def redirect_targets(url: str) -> list[str]:
    """주소의 쿼리에 든 다른 주소: link.naver.com/bridge?url=https://evil.top, google.com/url?q=https%3A%2F%2Fevil.top.
    공식 사이트의 이동 기능(오픈 리다이렉트)을 거쳐 가짜 사이트로 보내는 링크를 알아보려고 꺼낸다."""
    if "://" not in url:
        url = "http://" + url
    try:
        query = urlsplit(url.strip()).query
    except ValueError:
        return []
    found = []
    for _, value in parse_qsl(query, keep_blank_values=False):
        for _ in range(2):  # 두 번 인코딩한 값까지
            if value.lower().startswith(("http://", "https://")):
                found.append(value)
                break
            value = unquote(value)
    return found


def _domain_in_userinfo(url: str) -> bool:
    """'@' 앞에 도메인처럼 보이는 것을 넣은 주소: https://www.naver.com@evil.top (실제로는 evil.top으로 간다)."""
    if "://" not in url:
        url = "http://" + url
    try:
        user = urlsplit(url.strip()).username
    except ValueError:
        return False
    return bool(user) and "." in user


def analyze_url(url: str) -> list[DomainSignal]:
    host = extract_host(url)
    if not host:
        return []
    if _is_ip(host):
        return [DomainSignal("IP_HOST", "도메인 이름 대신 IP 주소로 된 사이트입니다")]
    if official_brand(host):
        return []
    if _domain_in_userinfo(url):
        return [DomainSignal("USERINFO_HOST", "'@' 앞의 주소는 꾸밈이고 실제로는 다른 사이트로 갑니다")]
    if _ip_like_prefix(host):
        return [DomainSignal("IP_LIKE_HOST", "IP 주소처럼 보이게 꾸민 도메인입니다")]
    if _gov_lookalike(host):
        return [DomainSignal("GOV_LOOKALIKE", "한국 정부 기관 이름을 단 주소지만 기관 주소(go.kr)가 아닙니다")]
    if lookalike := _lookalike_letters(host):
        return lookalike

    signals: list[DomainSignal] = []
    reg = registrable_domain(host)
    tokens = reg.split(".")[0].split("-")
    host_labels = host.split(".")

    for brand in BRANDS:
        official = brand.official_domains[0]
        for keyword in brand.keywords:
            if any(keyword in label for label in host_labels):
                signals.append(
                    DomainSignal(
                        "BRAND_IN_DOMAIN",
                        f"'{brand.name}' 이름이 들어 있지만 공식 도메인({official})이 아닙니다",
                        brand,
                    )
                )
                break
            close = any(
                _normalize(t) == keyword
                or (
                    brand.fuzzy
                    # 편집 거리는 길이 차보다 작을 수 없다. 아주 긴 라벨(1만 자)과 일일이 재지 않는다
                    and abs(len(t) - len(keyword)) <= _max_distance(keyword)
                    and 0 < edit_distance(t, keyword) <= _max_distance(keyword)
                )
                for t in tokens
                if len(t) >= 3
            )
            if close:
                signals.append(
                    DomainSignal(
                        "TYPOSQUAT",
                        f"'{official}'과 철자가 비슷한 도메인입니다",
                        brand,
                    )
                )
                break
    return signals
