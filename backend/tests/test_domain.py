import pytest

from app.detection.domain import analyze_url, edit_distance, extract_host, registrable_domain


def codes(url: str) -> list[str]:
    return [s.code for s in analyze_url(url)]


@pytest.mark.parametrize(
    "url",
    [
        "https://www.naver.com",
        "https://m.naver.com/news",
        "https://nid.naver.com/nidlogin.login",
        "https://www.daangn.com/articles/1",
        "https://m.bunjang.co.kr/products/1",
        "https://www.google.com",
        "https://github.com",
        "https://boss-shop.com",  # toss와 한 글자 차이지만 흔한 영어 단어
        "https://moss.kr",
        "https://this-site.com",  # nhis와 한 글자 차이
        "https://www.gov.kr",
        "https://www.hanjinkal.co.kr",
    ],
)
def test_official_or_unrelated_sites_are_clean(url):
    assert codes(url) == []


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://naevr-login.com/auth", "TYPOSQUAT"),  # 글자 순서 바뀜
        ("http://kaka0.com", "TYPOSQUAT"),  # 숫자 0으로 바꿔치기
        ("http://rnaver.com", "BRAND_IN_DOMAIN"),
        ("https://kakao-pay-secure.com", "BRAND_IN_DOMAIN"),
        ("https://login.naver.account-check.xyz", "BRAND_IN_DOMAIN"),
        ("https://bunjang-safepay.shop/pay?id=3", "BRAND_IN_DOMAIN"),
        ("https://daangm.com", "TYPOSQUAT"),
        ("http://192.168.0.10/login", "IP_HOST"),
        ("http://192.168.0.1.ip-verify.net/kb", "IP_LIKE_HOST"),
        ("https://t0ss-pay.com", "TYPOSQUAT"),  # 짧은 키워드도 숫자 바꿔치기는 잡는다
        ("https://netfiix-billing.com", "TYPOSQUAT"),
        ("https://nhis-check.cc", "BRAND_IN_DOMAIN"),
        ("https://hometax-refund.online", "BRAND_IN_DOMAIN"),
        ("https://cjlogis-kr.com/re", "BRAND_IN_DOMAIN"),
        ("https://police-kr.online/report", "GOV_LOOKALIKE"),
        ("https://nts-korea.top", "GOV_LOOKALIKE"),
        ("http://kr-court.help/a", "GOV_LOOKALIKE"),
    ],
)
def test_impersonating_domains_are_flagged(url, expected):
    assert expected in codes(url)


def test_extract_host_handles_missing_scheme_and_www():
    assert extract_host("www.Naver.com/abc") == "naver.com"


def test_registrable_domain_handles_kr_second_level():
    assert registrable_domain("m.bunjang.co.kr") == "bunjang.co.kr"
    assert registrable_domain("a.b.example.com") == "example.com"


def test_edit_distance_counts_transposition_as_one():
    assert edit_distance("naevr", "naver") == 1
    assert edit_distance("naver", "naver") == 0


def test_extension_default_brands_match_server():
    """확장은 서버 /v1/brands를 못 받을 때 기본 목록을 쓴다. 두 목록이 어긋나면 오프라인일 때만 판정이 달라진다."""
    import json
    import re
    from pathlib import Path

    from app.detection.brands import BRANDS

    ts = (Path(__file__).parents[2] / "extension" / "lib" / "brands.ts").read_text(encoding="utf-8")

    def as_list(src: str) -> list[str]:  # 여러 줄로 쓴 배열의 끝 쉼표를 지우고 JSON으로 읽는다
        return json.loads(re.sub(r",\s*\]", "]", src.replace("'", '"')))

    found = [
        (name, as_list(kw), as_list(dom), fuzzy != "false")
        for name, kw, dom, fuzzy in re.findall(
            r"name: '([^']+)',\s*keywords: (\[[^\]]*\]),\s*official_domains: (\[[^\]]*\])(?:,\s*fuzzy: (\w+))?",
            ts,
        )
    ]
    assert found == [(b.name, list(b.keywords), list(b.official_domains), b.fuzzy) for b in BRANDS]


@pytest.mark.parametrize("url", ["https://applied.com", "https://cloud.com/login", "https://pineapple.co.kr"])
def test_exact_only_brand_ignores_near_words(url):
    """'애플'은 fuzzy=False: 철자가 한두 글자 다른 흔한 낱말 도메인은 건드리지 않는다"""
    assert analyze_url(url) == []


def test_apple_lookalikes():
    assert {s.code for s in analyze_url("https://appleid-verify.support")} == {"BRAND_IN_DOMAIN"}
    assert {s.code for s in analyze_url("https://icl0ud-login.com")} == {"TYPOSQUAT"}  # 0 → o 정규화는 본다
    assert analyze_url("https://www.apple.com") == []


@pytest.mark.parametrize(
    "host",
    [
        # 2026-12-08 실제 사이트 111곳 점검에서 경고가 떴던 곳과 그 이웃
        "epostbank.go.kr",
        "www.shinhancard.com",
        "shinhansec.com",
        "shinhanlife.co.kr",
        "www.bccard.com",
        "www.coupangeats.com",
        "coupangplay.com",
        "hyundaicard.com",
        "lottecard.co.kr",
        "wooricard.com",
        "hanacard.co.kr",
        "tworld.co.kr",
        "kfcc.co.kr",
    ],
)
def test_real_korean_sites_have_no_signals(host):
    assert analyze_url(f"https://{host}/") == []


def test_brand_family_fakes_still_flagged():
    for host in ["shinhancard-login.com", "coupangeats-event.com", "epostbank-kr.com", "bccard-pay.com"]:
        assert analyze_url(f"https://{host}/"), host


@pytest.mark.parametrize(
    "host",
    ["joongang.co.kr", "hani.co.kr", "kcar.com", "kakaomobility.com", "tosspayments.com", "navercloudcorp.com"],
)
def test_news_sites_and_affiliates_are_not_typosquats(host):
    # 두 글자 차이(joongang ↔ joongna)는 철자 변형으로 보지 않고, 확인한 계열사 도메인은 공식으로 본다
    assert analyze_url(f"https://{host}/") == []


@pytest.mark.parametrize("host", ["joongan.com", "joongna-safe.com", "hanjn.com", "kbcrad.com", "kakoa.com"])
def test_one_letter_typosquats_still_flagged(host):
    assert analyze_url(f"https://{host}/")


@pytest.mark.parametrize(
    "url",
    [
        "https://www.police.go.kr",
        "https://met.police.uk",
        "https://www.gov.uk",
        "https://usa.gov",
        "https://www.korea.net",
    ],
)
def test_real_government_sites_are_not_gov_lookalikes(url):
    assert analyze_url(url) == []


def test_extension_gov_words_match_server():
    """정부 기관 흉내 주소를 보는 낱말 목록은 서버와 확장(domain.ts)에 같이 있다. 어긋나면 판정이 갈린다."""
    import re
    from pathlib import Path

    from app.detection.domain import _GOV_WORDS, _KOREA_WORDS

    ts = (Path(__file__).parents[2] / "extension" / "lib" / "domain.ts").read_text(encoding="utf-8")

    def ts_set(name: str) -> set[str]:
        body = re.search(rf"const {name} = new Set\(\[(.*?)\]\)", ts, re.S)
        assert body, name
        return set(re.findall(r"'([^']+)'", body.group(1)))

    assert ts_set("GOV_WORDS") == set(_GOV_WORDS)
    assert ts_set("KOREA_WORDS") == set(_KOREA_WORDS)


@pytest.mark.parametrize(
    "url",
    [
        "https://oliveyoung-sale.top",
        "https://hyundaicard-event.site",
        "https://lottecard.co.kr.secure-login.top",
        "https://ilogen-track.click",
        "https://lguplus-bill.online",
        "https://tworld-pay.top",
        "https://hyundalcard.com",
    ],
)
def test_added_card_telecom_retail_brand_lookalikes(url):
    assert analyze_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://www.oliveyoung.co.kr",
        "https://card.hyundaicard.com",
        "https://www.lottecard.co.kr",
        "https://www.ilogen.com",
        "https://shop.tworld.co.kr",
        "https://www.lguplus.com",
        "https://worldtour.com",
        "https://biologen.com",
        "https://lottemart.com",
        "https://lotteworld.com",
        "https://hyundaicapital.com",
        "https://skhynix.com",
    ],
)
def test_added_brands_leave_official_and_near_words_alone(url):
    assert analyze_url(url) == []


def test_real_sites_list_has_no_url_signals():
    """eval/real_sites.txt의 실제 국내 사이트(172곳)는 어떤 URL 신호도 받지 않아야 한다.
    브랜드를 넣거나 철자 비교를 바꿀 때 진짜 사이트에 경고가 뜨는 것을 막는다 (확장도 같은 목록을 본다)."""
    from pathlib import Path

    path = Path(__file__).parents[1] / "eval" / "real_sites.txt"
    hosts = [
        ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")
    ]
    assert len(hosts) >= 150
    flagged = {h: [s.code for s in analyze_url(f"https://{h}/")] for h in hosts}
    assert {h: c for h, c in flagged.items() if c} == {}


def test_url_blind_set_fakes_caution_and_real_low():
    """eval/urls/urls.tsv: 지어낸 사칭 주소는 모두 '주의' 이상, 진짜 주소는 모두 '낮음' (규칙만, 외부 조회 없이)."""
    from pathlib import Path

    from app import pipeline, services
    from app.schemas import CheckUrlRequest

    services.domain_age = None
    services.safe_browsing = None
    path = Path(__file__).parents[1] / "eval" / "urls" / "urls.tsv"
    wrong = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        label, url = line.split("\t")
        services.cache.clear()
        risky = pipeline.check_url(CheckUrlRequest(url=url)).risk != "low"
        if risky != (label == "bad"):
            wrong.append((label, url))
    assert wrong == []


@pytest.mark.parametrize(
    "url",
    ["https://www.naver.com@evil-login.top/x", "https://naver.com:443@kakao-auth.top", "http://naver.com%2F@evil.top"],
)
def test_domain_before_at_sign_is_flagged(url):
    assert {s.code for s in analyze_url(url)} == {"USERINFO_HOST"}


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pw@naver.com",
        "https://evil.top@naver.com",
        "https://admin@example.com",
        "https://www.naver.com/a@b",
    ],
)
def test_plain_userinfo_or_at_in_path_is_not_flagged(url):
    assert analyze_url(url) == []


def test_masking_keeps_the_at_sign_trick_inside_links(client):
    """'@' 앞에 진짜 주소를 쓴 링크를 메일로 보고 가리면(w***@evil.top) 꾸밈이 사라진다. 진짜 메일은 계속 가린다"""
    from app.detection.masking import mask_text

    assert "www.naver.com@evil-login.top" in mask_text("확인 https://www.naver.com@evil-login.top/x")
    assert mask_text("문의는 help@naver.com 으로") == "문의는 h***@naver.com 으로"
    body = client.post(
        "/v1/check/text", json={"text": "네이버 로그인 확인 https://www.naver.com@evil-login.top/x"}
    ).json()
    assert body["risk"] != "low"


@pytest.mark.parametrize(
    ("url", "target"),
    [
        ("https://link.naver.com/bridge?url=https://evil.top/x", "https://evil.top/x"),
        ("https://www.google.com/url?q=https%3A%2F%2Fevil.top", "https://evil.top"),
        ("https://a.com/r?to=https%253A%252F%252Fevil.top", "https://evil.top"),  # 두 번 인코딩
    ],
)
def test_redirect_targets_are_extracted(url, target):
    from app.detection.domain import redirect_targets

    assert redirect_targets(url) == [target]


def test_open_redirect_on_official_host_is_judged_by_its_target(client):
    text = "[CJ대한통운] 주소 불일치로 배송 보류 주소 수정 https://link.naver.com/bridge?url=https://cj-parcel.top"
    assert client.post("/v1/check/text", json={"text": text}).json()["risk"] != "low"
    ok = "[CJ대한통운] 배송 조회 https://link.naver.com/bridge?url=https://www.cjlogistics.com/ko/tool"
    assert client.post("/v1/check/text", json={"text": ok}).json()["risk"] == "low"
    body = client.post(
        "/v1/check/url", json={"url": "https://link.naver.com/bridge?url=https://kakaobank-login.com"}
    ).json()
    assert body["risk"] != "low"


@pytest.mark.parametrize("link", ["https://naver.me/xAbC12", "me2.do/xAbC12", "https://kko.to/abc"])
def test_official_company_shorteners_do_not_exempt_a_lure(client, link):
    # naver.me·me2.do·kko.to는 회사가 운영해도 누구나 아무 주소로 만들 수 있다
    text = f"[CJ대한통운] 주소 불일치로 배송 보류 주소 수정 {link}"
    assert client.post("/v1/check/text", json={"text": text}).json()["risk"] != "low"


def test_shortener_in_plain_chat_stays_low(client):
    assert client.post("/v1/check/text", json={"text": "오늘 회의 자료 naver.me/xAbC12"}).json()["risk"] == "low"


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("https://nаver.com/login", "HOMOGLYPH_HOST"),  # 키릴 문자 а
        ("https://xn--kkobank-2fgb.com", "HOMOGLYPH_HOST"),  # kаkаobank를 xn--로 쓴 것
        ("https://xn--80ak6aa92e.com", "HOMOGLYPH_HOST"),  # 키릴 문자로만 쓴 apple
        ("https://네이버.com", "BRAND_IN_DOMAIN"),
        ("https://카카오뱅크-로그인.com", "BRAND_IN_DOMAIN"),
    ],
)
def test_lookalike_letters_are_flagged(url, code):
    assert [s.code for s in analyze_url(url)] == [code]


@pytest.mark.parametrize("url", ["https://münchen.de", "https://xn--mnchen-3ya.de", "https://한글도메인.kr"])
def test_ordinary_non_latin_domains_are_not_flagged(url):
    assert analyze_url(url) == []
