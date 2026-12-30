"""URL에서 사칭 도메인(유사 도메인, 브랜드명 끼워 넣기)을 찾음. 확장 lib/domain.ts와 같은 규칙."""

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

from app.detection.brands import BRANDS, Brand

# 두 마디짜리 공개 접미사 가운데 자주 쓰는 것만 둠 (전체 목록은 Public Suffix List)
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


# 라틴 글자와 똑같이 보이는 키릴·그리스 글자 (nаver.com의 'а'는 키릴 문자). 브라우저는 xn--로 바꿔 보여 주기도 함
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
    """xn--로 바꾼 라벨을 원래 글자로 되돌림"""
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
    와 한글 브랜드 이름 주소(카카오뱅크.com)"""
    shown = _unicode_host(host)
    if shown.isascii():
        return []
    skeleton = shown.translate(_CONFUSABLES)
    labels = skeleton.split(".")
    for brand in BRANDS:
        official = nearest_official(host, brand)
        if skeleton.isascii() and (
            is_official(skeleton, brand) or any(k in label for k in brand.keywords for label in labels)
        ):
            return [
                DomainSignal("HOMOGLYPH_HOST", f"다른 나라 글자로 '{official}'을 흉내 낸 주소입니다", brand, official)
            ]
        name = brand.name.replace(" ", "")
        if _HANGUL_NAME.match(name) and any(name in label for label in labels):
            return [
                DomainSignal(
                    "BRAND_IN_DOMAIN",
                    f"'{brand.name}' 이름이 들어 있지만 공식 도메인({official})이 아닙니다",
                    brand,
                    official,
                )
            ]
    return []


@dataclass(frozen=True)
class DomainSignal:
    # TYPOSQUAT | BRAND_IN_DOMAIN | IP_HOST | IP_LIKE_HOST | GOV_LOOKALIKE | LURE_HOST | USERINFO_HOST | HOMOGLYPH_HOST
    code: str
    message: str
    brand: Brand | None = None
    official: str | None = None  # 흉내 낸 이름과 가장 가까운 공식 도메인


def extract_host(url: str) -> str:
    """스킴이 없는 입력도 받아서 소문자 호스트를 돌려줌"""
    if "://" not in url:
        url = "http://" + url
    try:
        host = (urlsplit(url.strip()).hostname or "").lower().rstrip(".")
    except ValueError:  # "http://[" 같은 깨진 주소. 메시지에 하나 끼어 있어도 검사는 계속함
        return ""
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
    """인접 문자 뒤바뀜(naevr)도 1로 세는 편집 거리 (optimal string alignment)"""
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
    """4글자 이하 키워드는 한 글자만 달라도 흔한 영어 단어가 된다(toss → boss, loss). 그래서 철자 변형만 봄

    7글자까지는 한 글자 차이만 봄. 두 글자를 허용하면 진짜 사이트가 걸림
    (joongang.co.kr → joongna, hani.co.kr → hanjin, kcar.com → kbcard). 실제 사칭 도메인은 대개 한 글자 차이
    """
    if len(keyword) <= 4:
        return 0
    return 1 if len(keyword) <= 7 else 2


# 브랜드와 한 글자 차이지만 흔한 영어 낱말 (epost·naver·karrot). one-post.com, never-late.com이 사칭으로 걸리지 않게
_COMMON_WORDS = frozenset({"post", "never", "carrot"})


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


# 한국 정부 기관은 go.kr만 씀. "police-kr.online", "nts-korea.top", "gov-kr.site"처럼 '한국'과 기관 이름을 붙이고도
# .kr이 아닌 주소는 기관을 흉내 낸 것임. 'police'만으로는 보지 않음 (met.police.uk 같은 다른 나라 경찰)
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
        "post",  # 우체국 (post-kr.vip)
    }
)
_KOREA_WORDS = frozenset({"kr", "korea", "korean"})


def _gov_lookalike(host: str) -> bool:
    if host.endswith(".kr"):
        return False
    words = {w for label in host.split(".")[:-1] for w in label.split("-")}
    if any(w.rstrip("0123456789") == "minwon" for w in words):  # 우리말 '민원'이라 나라 이름이 없어도 한국 기관 흉내
        return True
    return bool(words & _GOV_WORDS) and bool(words & _KOREA_WORDS)


# 과태료·부고·결제 문자에 붙는 이름. 다른 나라 회사 이름과 겹칠 수 있어, 값싸게 쓰고 버리는 도메인에서만 봄
# 청첩장(wedding, card)은 넣지 않음: 개인이 이런 도메인으로 진짜 청첩장을 만듦
# 문자로 온 청첩장 링크는 글 규칙(청첩장 문구 + 링크)이 봄
_CHEAP_TLDS = frozenset(
    "top xyz cyou vip icu cfd sbs click buzz shop store site online live club help "
    "info link cc me life fun pro work space website rest bar lol".split()
)
_LURE_NAMES = frozenset(
    {
        "efine",
        "wetax",
        "epeople",
        "bugo",
        "bugojang",
        "gwataeryo",
        "npay",
        "safepay",
        "kbank",
        "minsaeng",
        "sobicoupon",
        "jiwongeum",
        "gwanse",
        "tonggwan",
        "unipass",
        "koreapost",
    }
)


def _joined_tokens(label: str) -> list[str]:
    """하이픈으로 쪼갠 이름을 이어 붙인 것: "woori-bank-event" → wooribank, wooribankevent, bankevent"""
    parts = label.split("-")[:8]  # 아주 긴 라벨에서 느려지지 않게
    return ["".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 2, len(parts) + 1)]


def _lure_name(host: str) -> bool:
    labels = host.split(".")
    if labels[-1] not in _CHEAP_TLDS:
        return False
    names = [n for label in labels[:-1] for n in (*label.split("-"), *_joined_tokens(label))]
    return any(n.rstrip("0123456789") in _LURE_NAMES or n.startswith("npay") for n in names)


# 브랜드 목록에 없는 큰 서비스. 이름만으로는 보지 않고, 로그인·결제를 부추기는 말이 하이픈으로 붙었을 때만 봄
# (google-account-verify.com). 확장 lib/domain.ts와 같게
_BIG_SERVICES = frozenset(
    "google gmail youtube facebook whatsapp telegram tiktok paypal amazon microsoft outlook binance aliexpress temu "
    "lotteon gmarket 11st steam discord kepco ssg interpark dhl fedex "
    "chatgpt openai disneyplus tving wavve watcha yanolja goodchoice airbnb agoda ticketlink yes24 skt uplus "
    "office365 microsoft365 onedrive linkedin samsung coinone korbit gopax bybit okx metamask trustwallet coinbase "
    "nps nhis hometax wetax efine minwon gov24 epost ebay musinsa zigzag oliveyoung baemin yogiyo spotify "
    "icloud apple netflix instagram danggeun koreapost unipass".split()
)
_LOGIN_WORDS = frozenset(
    "login signin verify verification account support secure security kr event gift refund help billing update "
    "pay payment auth cs unlock recovery copyright police gov usim esim renew renewal cancel id kyc airdrop "
    "appeal".split()
)
# 값싸게 쓰고 버리는 도메인에서만 함께 보는 말 (dhl-korea.top, interpark-ticket.shop)
_SHOP_WORDS = frozenset(
    "korea ticket shop mall sale outlet parcel track tracking delivery customs center coupon nitro premium "
    "trade".split()
)
# 흔한 낱말이기도 한 이름. 계정을 노리는 말과 함께일 때만 봄 (meta-appeal.click, ledger-live.support)
_VAGUE_SERVICES = frozenset("meta ledger".split())
_ACCOUNT_WORDS = frozenset("appeal copyright verify verification unlock recovery support kyc airdrop".split())
_BADGE_WORDS = frozenset("verify verified verification blue".split())
# 기관 약칭에 go를 이어 go.kr처럼 보이게 한 이름 (fss-go.click)
_AGENCIES = frozenset("fss spo nps nhis nts kisa fsc police customs moel mois epost".split())
# 유심 교체 사칭 (kt-usim.top). 통신사 이름은 짧아 이 말과 함께일 때만 봄
_TELECOMS = frozenset("kt skt lg lgu uplus tworld".split())
_SIM_WORDS = frozenset("usim esim".split())
# paypal.com.account-check.net: 진짜 주소를 앞부분에 통째로 넣음
_INNER_SITE = re.compile(r"(?:^|\.)([a-z0-9-]+)\.(?:com|net|kr|co\.kr|or\.kr|go\.kr|co\.jp)\.$")
# 앞부분에 고객사 주소를 그대로 쓰는 전송망
_DELIVERY_NETWORKS = frozenset(
    "akamaized.net akamai.net edgekey.net edgesuite.net akadns.net cloudflare.net cloudfront.net fastly.net "
    "cdngc.net gccdn.net amazonaws.com azurefd.net trafficmanager.net".split()
)
_FAKE_PUBLIC = re.compile(r"-(?:go|or|co)-?kr(?:-|$)")


def _disguise(host: str) -> str | None:
    """주소 뒷부분을 속이는 이름. 까닭을 돌려줌"""
    reg = registrable_domain(host)
    if reg.endswith((".go.kr", ".ac.kr")):
        return None
    name = reg.split(".")[0]
    # netflix.com-billing.info: 앞부분만 보면 netflix.com 같지만 실제 주소는 com-billing.info다
    before = [x for x in host[: -len(reg)].split(".") if x not in ("", "www", "m")]
    if before and name.startswith(("com-", "net-", "kr-")):
        return f"앞부분은 꾸밈이고 실제 주소는 '{reg}'입니다"
    inner = _INNER_SITE.search(host[: -len(reg)])
    if inner and inner[1].rstrip("0123456789") in _BIG_SERVICES and reg not in _DELIVERY_NETWORKS:
        return f"앞부분은 꾸밈이고 실제 주소는 '{reg}'입니다"
    if _FAKE_PUBLIC.search(name) or (reg.endswith(".kr") and name.endswith(("-go", "-or"))):
        return "기관·회사 주소(go.kr, or.kr, co.kr)처럼 보이게 하이픈으로 이은 주소입니다"
    words = set(name.split("-"))
    words |= {w.rstrip("0123456789") for w in words}
    if words & _TELECOMS and words & _SIM_WORDS:
        return "통신사 이름에 유심 교체 같은 말을 붙인 주소입니다"
    tld = reg.rsplit(".", 1)[-1]
    cheap = tld in _CHEAP_TLDS
    if "-" in name and tld in (
        "gift",
        "support",
        "help",
    ):  # telegram-premium.gift, microsoft-alert.support: 끝 이름도 낱말로 씀
        words.add(tld)
    if "badge" in words and words & _BADGE_WORDS:
        return "계정 인증 배지를 준다며 로그인하게 하는 이름의 주소입니다"
    if cheap and "go" in words and words & _AGENCIES:
        return "기관·회사 주소(go.kr, or.kr, co.kr)처럼 보이게 하이픈으로 이은 주소입니다"
    if words & _VAGUE_SERVICES and words & _ACCOUNT_WORDS:
        return "유명 서비스 이름에 로그인·결제 같은 말을 붙인 주소입니다"
    if words & _BIG_SERVICES and words & (_LOGIN_WORDS | _SHOP_WORDS if cheap else _LOGIN_WORDS):
        return "유명 서비스 이름에 로그인·결제 같은 말을 붙인 주소입니다"
    return None


def _split_keyword(host: str, keyword: str) -> bool:
    """브랜드 이름을 하이픈으로 쪼갠 주소(woori-bank.top, cj-logistics.top). 짧은 이름은 딱 맞을 때만 봄
    ("up-bitcoin"이 upbit로 걸리지 않게)"""
    if len(keyword) < 5:
        return False
    return any(
        n.rstrip("0123456789") == keyword.rstrip("0123456789") if len(keyword) < 7 else n.startswith(keyword)
        for label in host.split(".")
        if "-" in label
        for n in _joined_tokens(label)
    )


_KOREAN_PARTS = (("뱅크", "bank"), ("은행", "bank"), ("페이", "pay"), ("카드", "card"))


def nearest_official(host: str, brand: Brand) -> str:
    """흉내 낸 이름과 가장 가까운 공식 도메인: kakao-bank.top은 kakao.com이 아니라 kakaobank.com.
    딱 맞는 이름 → 들어 있는 이름 → 한 글자 다른 이름 순서로 찾고, 없으면 대표 도메인(맨 앞)"""
    first = brand.official_domains[0]
    names = {d.split(".")[0]: d for d in reversed(brand.official_domains)}
    names.pop(first.split(".")[0])
    if not names:
        return first
    shown = _unicode_host(host).translate(_CONFUSABLES)
    if brand.keywords:
        shown = shown.replace(brand.name, brand.keywords[0])
    for korean, english in _KOREAN_PARTS:
        shown = shown.replace(korean, english)
    runs = [r for label in shown.split(".") for r in (*label.split("-"), *_joined_tokens(label))]
    runs += [_normalize(r) for r in runs]
    longest = sorted(names, key=lambda n: (-len(n), n))
    # kakaopaysecure는 kakaopaysec(증권)이 아니라 kakaopay다: 다른 이름을 늘인 것은 딱 맞을 때만 봄
    short = [n for n in longest if not any(n != o and n.startswith(o) for o in names)]
    for found in (
        (n for n in longest if n in runs),
        (n for n in short if any(n in r for r in runs)),
        (n for n in short if len(n) >= 8 and any(abs(len(r) - len(n)) <= 1 and edit_distance(r, n) == 1 for r in runs)),
    ):
        if name := next(found, None):
            return names[name]
    return first


# 누구나 아무 주소로 만들 수 있는 단축 주소. 회사가 운영해도(naver.me, me2.do는 네이버, kko.to는 카카오)
# 메시지 안에서는 공식 링크로 치지 않음: 미끼 문자에 붙으면 어디로 갈지 모름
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


# go.kr(정부 기관)과 ac.kr(대학)은 기관만 등록할 수 있음
# semas.or.kr은 소상공인시장진흥공단 정책자금 주소
_INSTITUTION_DOMAINS = ("go.kr", "ac.kr", "semas.or.kr")


def is_official_host(host: str) -> bool:
    """미끼 링크로 세지 않을 주소. naver.me처럼 공식 회사가 운영해도 아무 주소로 보낼 수 있는 단축 주소는 뺌"""
    if is_shortener(host):
        return False
    return official_brand(host) is not None or any(host == d or host.endswith("." + d) for d in _INSTITUTION_DOMAINS)


# 해외 유명 서비스의 공식 주소. 진짜 로그인·결제 안내("Please visit paypal.com to verify")를 미끼 링크로 보지 않음
_GLOBAL_OFFICIAL = frozenset(
    "paypal.com amazon.com amazon.co.jp microsoft.com spotify.com binance.com coinbase.com ups.com fedex.com usps.com "
    "steampowered.com openai.com chatgpt.com adobe.com airbnb.com airbnb.co.kr booking.com agoda.com aliexpress.com "
    "temu.com ebay.com accounts.google.com myaccount.google.com support.google.com play.google.com "
    "pay.google.com".split()
)
# 누구나 글·파일을 올릴 수 있는 곳은 계정 화면만 공식으로 봄 (github.com/아무개/…는 아님)
_GLOBAL_OPEN = frozenset(
    "github.com facebook.com x.com twitter.com linkedin.com discord.com dropbox.com google.com".split()
)
_ACCOUNT_PATHS = frozenset("login signin account accounts settings security password_reset checkpoint help".split())


def is_official_link(url: str) -> bool:
    host = extract_host(url)
    if is_official_host(host):
        return True
    # 이동 링크(google.com/url?q=…)와 '@' 앞을 꾸민 주소는 공식으로 치지 않음
    if redirect_targets(url) or _domain_in_userinfo(url):
        return False
    if any(host == d or host.endswith("." + d) for d in _GLOBAL_OFFICIAL):
        return True
    if host.removeprefix("www.") not in _GLOBAL_OPEN:
        return False
    try:
        path = urlsplit(url if "://" in url else "http://" + url).path
    except ValueError:
        return False
    first = path.strip("/").split("/")[0].lower()
    return first == "" or first in _ACCOUNT_PATHS


# 누구나 아는 사이트. '낯선 링크'로 세지 않음. 미끼 문구와 함께 온 링크(LURE_LINK)나 돈 요구는 그대로 봄
# 남이 글·설문·상점을 올려 링크로 쓰는 곳(구글 문서·노션·오픈마켓)은 넣지 않음
_KNOWN_SITES = frozenset(
    {
        "youtube.com",
        "youtu.be",
        "wikipedia.org",
        "namu.wiki",
        "koreanair.com",
        "flyasiana.com",
        "jejuair.net",
        "twayair.com",
        "korail.com",
        "letskorail.com",
        "srail.or.kr",
        "kepco.co.kr",
        "nps.or.kr",
        "hira.or.kr",
        "fss.or.kr",
        "kisa.or.kr",
        "lh.or.kr",
        "q-net.or.kr",
        "ex.co.kr",
        "yna.co.kr",
        "chosun.com",
        "joongang.co.kr",
        "donga.com",
        "hani.co.kr",
        "khan.co.kr",
        "mk.co.kr",
        "hankyung.com",
        "kbs.co.kr",
        "imbc.com",
        "sbs.co.kr",
        "ytn.co.kr",
        "yes24.com",
        "kyobobook.co.kr",
        "aladin.co.kr",
        "kurly.com",
        "samsung.com",
        "hyundai.com",
        "kia.com",
    }
)


def is_known_site(host: str) -> bool:
    return registrable_domain(host) in _KNOWN_SITES


def redirect_targets(url: str) -> list[str]:
    """주소의 쿼리에 든 다른 주소: link.naver.com/bridge?url=https://evil.top, google.com/url?q=https%3A%2F%2Fevil.top.
    공식 사이트의 이동 기능(오픈 리다이렉트)을 거쳐 가짜 사이트로 보내는 링크를 알아보려고 꺼냄"""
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
    """'@' 앞에 도메인처럼 보이는 것을 넣은 주소: https://www.naver.com@evil.top (실제로는 evil.top으로 감)"""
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
    # 정부·대학만 등록하는 주소는 그 이름을 의심하지 않음 (shinhan.ac.kr은 신한대학교). 앞에 붙인 이름은 그대로 봄
    institution = reg.endswith((".go.kr", ".ac.kr"))
    tokens = [] if institution else reg.split(".")[0].split("-")
    host_labels = (host[: -len(reg)] if institution else host).split(".")

    for brand in BRANDS:
        official = nearest_official(host, brand)
        for keyword in brand.keywords:
            if any(keyword in label for label in host_labels) or (not institution and _split_keyword(host, keyword)):
                signals.append(
                    DomainSignal(
                        "BRAND_IN_DOMAIN",
                        f"'{brand.name}' 이름이 들어 있지만 공식 도메인({official})이 아닙니다",
                        brand,
                        official,
                    )
                )
                break
            close = any(
                _normalize(t) == keyword
                or (
                    brand.fuzzy
                    # 편집 거리는 길이 차보다 작을 수 없음. 아주 긴 라벨(1만 자)과 일일이 재지 않음
                    and abs(len(t) - len(keyword)) <= _max_distance(keyword)
                    and 0 < edit_distance(t, keyword) <= _max_distance(keyword)
                )
                for t in tokens
                if len(t) >= 3 and t not in _COMMON_WORDS
            )
            if close:
                signals.append(
                    DomainSignal(
                        "TYPOSQUAT",
                        f"'{official}'과 철자가 비슷한 도메인입니다",
                        brand,
                        official,
                    )
                )
                break
    if not signals and (disguise := _disguise(host)):
        signals.append(DomainSignal("LURE_HOST", disguise))
    if not signals and _lure_name(host):
        signals.append(DomainSignal("LURE_HOST", "과태료·부고·결제 사기 문자에 자주 쓰이는 이름의 주소입니다"))
    return signals
