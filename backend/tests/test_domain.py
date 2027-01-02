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
        ("https://t0ss-pay.com", "TYPOSQUAT"),  # 짧은 키워드도 숫자 바꿔치기는 잡음
        ("https://netfiix-billing.com", "TYPOSQUAT"),
        ("https://nhis-check.cc", "BRAND_IN_DOMAIN"),
        ("https://hometax-refund.online", "BRAND_IN_DOMAIN"),
        ("https://cjlogis-kr.com/re", "BRAND_IN_DOMAIN"),
        ("https://police-kr.online/report", "GOV_LOOKALIKE"),
        ("https://nts-korea.top", "GOV_LOOKALIKE"),
        ("http://kr-court.help/a", "GOV_LOOKALIKE"),
        ("https://minwon24.top", "GOV_LOOKALIKE"),
        ("https://woori-bank.top", "BRAND_IN_DOMAIN"),  # 하이픈으로 쪼갠 이름
        ("https://cj-logistics.top/a", "BRAND_IN_DOMAIN"),
        ("https://gov-24.me", "BRAND_IN_DOMAIN"),
        ("https://e-fine24.cyou", "LURE_HOST"),
        ("https://bugo-info.top/3", "LURE_HOST"),
        ("https://npay-order.shop/8812", "LURE_HOST"),
        ("https://ibk-bank.co", "BRAND_IN_DOMAIN"),
        ("https://kisa-or-kr.com", "LURE_HOST"),
        ("https://paypal.com.account-check.net", "LURE_HOST"),
        ("https://amazon.co.jp.order-update.top", "LURE_HOST"),
        ("https://office365-verify.com", "LURE_HOST"),
        ("https://kt-usim.top", "LURE_HOST"),
        ("https://yanolja-refund.com", "LURE_HOST"),
        ("https://spotify-renewal.com", "LURE_HOST"),
        ("https://dhl-korea.top", "LURE_HOST"),
        ("https://kepco-pay.com", "LURE_HOST"),
        ("https://fss-or.kr", "LURE_HOST"),
        ("https://google-account-verify.com", "LURE_HOST"),
        ("https://netfIix.com-billing.info", "LURE_HOST"),
        ("https://telegram-kr.com/login", "LURE_HOST"),
    ],
)
def test_impersonating_domains_are_flagged(url, expected):
    assert expected in codes(url)


@pytest.mark.parametrize(
    "host",
    [
        "www.com-tech.co.kr",
        "telegram.org",
        "cloud.google.com",
        "www.ibk.co.kr",
        "steam-games.net",
        "color-kr.com",
        "kr-asia.com",
    ],
)
def test_similar_looking_real_names_have_no_signal(host):
    assert codes(f"https://{host}") == []


@pytest.mark.parametrize(
    "host",
    [
        "efine.go.kr",
        "minwon.go.kr",
        "bugo.co.kr",
        "safepay.com",
        "kbank.com",
        "one-post.com",
        "never-late.com",
        "up-bitcoin.com",
        "refine.store",
        "define.xyz",
        "kim-wedding.site",
        "my-shop.store",
        "pay-help.shop",
        "un-paid.info",
    ],
)
def test_ordinary_names_near_the_lure_names_are_clean(host):
    assert not codes(f"https://{host}/")


def test_extract_host_handles_missing_scheme_and_www():
    assert extract_host("www.Naver.com/abc") == "naver.com"


def test_registrable_domain_handles_kr_second_level():
    assert registrable_domain("m.bunjang.co.kr") == "bunjang.co.kr"
    assert registrable_domain("a.b.example.com") == "example.com"


def test_edit_distance_counts_transposition_as_one():
    assert edit_distance("naevr", "naver") == 1
    assert edit_distance("naver", "naver") == 0


def test_extension_default_brands_match_server():
    """확장은 서버 /v1/brands를 못 받을 때 기본 목록을 씀. 두 목록이 어긋나면 오프라인일 때만 판정이 달라짐"""
    import json
    import re
    from pathlib import Path

    from app.detection.brands import BRANDS

    ts = (Path(__file__).parents[2] / "extension" / "lib" / "site" / "brands.ts").read_text(encoding="utf-8")

    def as_list(src: str) -> list[str]:  # 여러 줄로 쓴 배열의 끝 쉼표를 지우고 JSON으로 읽음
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
    """'애플'은 fuzzy=False: 철자가 한두 글자 다른 흔한 낱말 도메인은 건드리지 않음"""
    assert analyze_url(url) == []


def test_apple_lookalikes():
    assert {s.code for s in analyze_url("https://appleid-verify.support")} == {"BRAND_IN_DOMAIN"}
    assert {s.code for s in analyze_url("https://icl0ud-login.com")} == {"TYPOSQUAT"}  # 0 → o 정규화는 봄
    assert analyze_url("https://www.apple.com") == []


@pytest.mark.parametrize(
    "host",
    [
        # 오경고가 나기 쉬운 실제 사이트와 그 이웃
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
    # 두 글자 차이(joongang ↔ joongna)는 철자 변형으로 보지 않고, 확인한 계열사 도메인은 공식으로 봄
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
    """정부 기관 흉내 주소를 보는 낱말 목록은 서버와 확장(domain.ts)에 같이 있음. 어긋나면 판정이 갈림"""
    import re
    from pathlib import Path

    from app.detection.domain import _GOV_WORDS, _KOREA_WORDS

    ts = (Path(__file__).parents[2] / "extension" / "lib" / "site" / "domain.ts").read_text(encoding="utf-8")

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
    """eval/real_sites.txt의 실제 국내 사이트(172곳)는 어떤 URL 신호도 받지 않아야 함
    브랜드를 넣거나 철자 비교를 바꿀 때 진짜 사이트에 경고가 뜨는 것을 막음 (확장도 같은 목록을 봄)"""
    from pathlib import Path

    path = Path(__file__).parents[1] / "eval" / "real_sites.txt"
    hosts = [
        ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")
    ]
    assert len(hosts) >= 150
    flagged = {h: [s.code for s in analyze_url(f"https://{h}/")] for h in hosts}
    assert {h: c for h, c in flagged.items() if c} == {}


def test_url_blind_set_fakes_caution_and_real_low():
    """eval/urls/urls.tsv: 지어낸 사칭 주소는 모두 '주의' 이상, 진짜 주소는 모두 '낮음' (규칙만, 외부 조회 없이)"""
    from pathlib import Path

    from app import services
    from app.checks import url as url_check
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
        risky = url_check.check_url(CheckUrlRequest(url=url)).risk != "low"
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
    """'@' 앞에 진짜 주소를 쓴 링크를 메일로 보고 가리면(w***@evil.top) 꾸밈이 사라짐. 진짜 메일은 계속 가림"""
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
    # naver.me·me2.do·kko.to는 회사가 운영해도 누구나 아무 주소로 만들 수 있음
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


@pytest.mark.parametrize(
    ("url", "official"),
    [
        ("https://xn--kkobank-2fgb.com", "kakaobank.com"),
        ("https://kakao-bank.top", "kakaobank.com"),
        ("https://kakaobank-login.com", "kakaobank.com"),
        ("https://kakaobanklogin.com", "kakaobank.com"),
        ("https://kakaobamk.com", "kakaobank.com"),
        ("https://카카오뱅크.com", "kakaobank.com"),
        ("https://kakao-pay-secure.com", "kakaopay.com"),
        ("https://kakaopaysecure.com", "kakaopay.com"),
        ("https://kakaopaysec-event.top", "kakaopaysec.com"),
        ("https://kakao-login.top", "kakao.com"),
        ("http://kaka0.com", "kakao.com"),
        ("https://toss-bank.top", "tossbank.com"),
        ("https://t0ss-bank.com", "tossbank.com"),
        ("https://shinhan-card.shop", "shinhancard.com"),
        ("https://신한카드.com", "shinhancard.com"),
        ("https://nhbank-login.top", "nhbank.com"),
        ("https://icloud-login.top", "icloud.com"),
        ("https://naevr-login.com", "naver.com"),
        ("https://coupang-event.top", "coupang.com"),
    ],
)
def test_nearest_official_domain_is_suggested(client, url, official):
    """extension/lib/domain.test.ts와 같은 목록"""
    signals = analyze_url(url)
    assert signals[0].official == official
    assert client.post("/v1/check/url", json={"url": url}).json()["official_url"] == f"https://{official}"


@pytest.mark.parametrize(
    "host",
    ["kakaopage.com", "toss.tech", "www.coupang.jobs", "www.shinhangroup.com", "nonghyupmall.com"]
    + ["epost.kr", "www.shinhan.ac.kr"],
)
def test_affiliate_and_university_sites_are_quiet(host):
    assert analyze_url(f"https://{host}/") == []


@pytest.mark.parametrize(
    "host",
    ["shinhan.hacked.ac.kr", "kakaopage-event.com", "toss.tech.login-check.top", "coupang-jobs.com"]
    + ["shinhan-ac.kr", "epost-kr.com"],
)
def test_names_next_to_affiliates_still_warn(host):
    assert analyze_url(f"https://{host}/")


@pytest.mark.parametrize(
    "url",
    [
        "https://gov24-support.click/",
        "https://meta-appeal.click/",
        "https://facebook-support.center/",
        "https://microsoft-alert.support/",
        "https://x-verify-badge.com/",
        "https://telegram-premium.gift/",
        "https://discord-nitro.gift/",
        "https://steam-trade.click/",
        "https://binance-kyc.top/",
        "https://bithumb-airdrop.site/",
        "https://ledger-live.support/",
        "https://danggeun-pay.xyz/",
        "https://fss-go.click/",
        "https://koreapost-kr.top/",
        "https://min-saeng.click/",
        "https://sobi-coupon.shop/",
        "https://unipass-kr.click/",
        "https://meta-verify.top/",
        "https://ledger-support.com/",
        "https://telegram-gift.support/",
        "https://binance-airdrop.com/",
        "https://okx-kyc.com/",
        "https://instagram-badge-verify.com/",
        "https://spo-go.top/",
        "https://nhis-go.xyz/",
        "https://minsaeng-coupon.shop/",
        "https://min-saeng24.top/",
        "https://sobi-coupon24.click/",
        "https://unipass-pay.top/",
        "https://koreapost-kr.com/",
        "https://gwanse-pay.top/",
        "https://tong-gwan.click/",
        "https://danggeun-event.top/",
        "https://steam-gift.shop/",
    ],
)
def test_service_names_with_account_words_are_flagged(url):
    assert analyze_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://help.naver.com/",
        "https://support.toss.im/",
        "https://pay.kakao.com/",
        "https://www.gov.kr/",
        "https://hometax.go.kr/",
        "https://ems.epost.go.kr/",
        "https://www.cjlogistics.com/",
        "https://www.hanjin.com/",
        "https://help.netflix.com/",
        "https://help.disneyplus.com/",
        "https://help.instagram.com/",
        "https://transparency.meta.com/",
        "https://www.facebook.com/",
        "https://support.tiktok.com/",
        "https://support.apple.com/",
        "https://support.microsoft.com/",
        "https://help.x.com/",
        "https://telegram.org/",
        "https://discord.com/",
        "https://store.steampowered.com/",
        "https://upbit.com/",
        "https://www.binance.com/",
        "https://www.bithumb.com/",
        "https://www.ledger.com/",
        "https://www.musinsa.com/",
        "https://www.coupang.com/",
        "https://www.11st.co.kr/",
        "https://www.baemin.com/",
        "https://www.daangn.com/",
        "https://m.bunjang.co.kr/",
        "https://web.joongna.com/",
        "https://obank.kbstar.com/",
        "https://www.shinhancard.com/",
        "https://banking.nonghyup.com/",
        "https://www.police.go.kr/",
        "https://www.fss.or.kr/",
        "https://unipass.customs.go.kr/",
        "https://www.meta.com/",
        "https://metacritic.com/",
        "https://supportive.com/",
        "https://coupon-network.com/",
        "https://safe-t.com/",
        "https://gift-ideas.co.kr/",
        "https://verified.org/",
        "https://trade-news.com/",
        "https://parcelforce.com/",
        "https://penpal-world.net/",
        "https://obituaries.com/",
        "https://customer-care.org/",
        "https://dangeun-farm.kr/",
        "https://kyc-chain.com/",
        "https://meta-analysis.com/",
        "https://metasupport.io/",
        "https://ledger-accounting.com/",
        "https://general-ledger.com/",
        "https://badge-shop.com/",
        "https://name-badge.kr/",
        "https://x-ray-support.com/",
        "https://unipass.com/",
        "https://gift-support.com/",
        "https://live-support.com/",
        "https://pokemon-go.club/",
        "https://gogo-police.com/",
        "https://go-travel.site/",
        "https://let-go.club/",
        "https://premium-gift.com/",
        "https://trade-support.com/",
        "https://nitro-gym.com/",
        "https://danggeun.com/",
        "https://danggeun-farm.kr/",
        "https://koreapostcard.com/",
        "https://discord.gift/",
        "https://steam-deck.guide/",
        "https://apple-farm.shop/",
        "https://meta-verse.shop/",
        "https://tonggwan-dong.kr/",
        "https://samsung-tradein.com/",
        "https://amazon-river.travel/",
    ],
)
def test_ordinary_sites_with_similar_words_are_quiet(url):
    assert analyze_url(url) == []


@pytest.mark.parametrize(
    ("url", "official"),
    [
        ("https://github.com/login", True),
        ("https://www.paypal.com/signin", True),
        ("https://github.com/evil/repo", False),
        ("https://www.google.com/url?q=https://evil.top", False),
        ("https://google.com/amp/s/evil.top", False),
        ("https://paypal.com@evil.top", False),
        ("https://paypal.com.evil.top", False),
        ("https://docs.google.com/forms/x", False),
        ("https://facebook.com/securityteam", False),
        ("https://notpaypal.com", False),
    ],
)
def test_overseas_services_are_official_only_on_their_own_pages(url, official):
    from app.detection.domain import is_official_link

    assert is_official_link(url) is official


# 공식 주소를 비튼 꼴. 브랜드를 새로 넣거나 규칙을 고칠 때 잡던 꼴을 놓치지 않는지 봄
@pytest.mark.parametrize("name", ["naver", "kakao", "hometax", "coupang", "kbstar", "netflix", "instagram"])
@pytest.mark.parametrize("shape", ["{}-go.kr", "{}-co-kr.com", "{}.top", "my-{}.com", "{}.com.secure-check.com"])
def test_reshaped_official_names_are_flagged(name, shape):
    assert codes(f"https://{shape.format(name)}/login")
