import re
import time

import pytest
from fastapi.testclient import TestClient

from app import services
from app.main import app
from app.stores.blocklist import Entry


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_brands_lists_official_domains(client):
    body = client.get("/v1/brands").json()
    naver = next(b for b in body if b["name"] == "네이버")
    assert "naver.com" in naver["official_domains"]


def test_check_url_requires_install_id():
    res = TestClient(app).post("/v1/check/url", json={"url": "https://naver.com"})
    assert res.status_code == 422


@pytest.mark.parametrize("url", ["javascript:alert(1)", "data:text/html,x", "about:blank", "http://a.com:99999/"])
def test_check_url_odd_schemes_and_ports_do_not_crash(client, url):
    """확장은 http(s)만 보내지만, 다른 클라이언트가 보낸 이상한 주소로 500이 나면 안 됨"""
    res = client.post("/v1/check/url", json={"url": url})
    assert res.status_code == 200, res.text


def test_check_url_flags_typosquat_with_official_link(client):
    res = client.post("/v1/check/url", json={"url": "https://naevr-login.com/auth"})
    body = res.json()
    assert res.status_code == 200
    assert body["risk"] in {"caution", "high"}
    assert body["official_url"] == "https://naver.com"
    assert any(r["code"] == "TYPOSQUAT" for r in body["reasons"])


def test_check_url_blocklisted_typosquat_is_high(client):
    services.blocklist.upsert([Entry(url="https://kakao-pay-secure.com/x", source="manual")])
    body = client.post("/v1/check/url", json={"url": "https://kakao-pay-secure.com/x"}).json()
    assert body["risk"] == "high"
    assert body["score"] >= 70


def test_check_url_second_call_is_cached(client):
    client.post("/v1/check/url", json={"url": "https://example.org"})
    assert client.post("/v1/check/url", json={"url": "https://example.org"}).json()["cached"]


def test_check_text_secondhand_scam_with_fake_pay_link(client):
    text = "카톡으로 대화해요. 안전결제 링크 보내드릴게요 https://bunjang-safepay.shop/pay"
    body = client.post("/v1/check/text", json={"text": text, "context": "secondhand"}).json()
    assert body["scam_type"] == "secondhand"
    assert body["risk"] in {"caution", "high"}
    assert body["actions"]


def test_check_text_ordinary_message_is_low(client):
    body = client.post("/v1/check/text", json={"text": "내일 회의 3시로 옮겼어요"}).json()
    assert body["risk"] == "low"
    assert body["scam_type"] is None


def test_check_text_rejects_non_hash_identifiers(client):
    """번호 원문이 해시 자리에 들어오면 받지 않음 (확장 버그로 원문이 새는 것을 서버에서도 막음)"""
    res = client.post("/v1/check/text", json={"text": "안녕", "identifier_hashes": ["01012345678"]})
    assert res.status_code == 422


def test_check_text_rejects_long_input(client):
    res = client.post("/v1/check/text", json={"text": "가" * 2001})
    assert res.status_code == 400


def test_rate_limit_returns_429(client):
    for _ in range(20):
        client.post("/v1/check/url", json={"url": "https://example.org"})
    blocked = client.post("/v1/check/url", json={"url": "https://example.org"})
    assert blocked.status_code == 429
    assert "1분 뒤" in blocked.json()["detail"]


def test_day_limit_does_not_say_wait_a_minute(client):
    from app.config import get_settings

    settings = get_settings().model_copy(update={"rate_limit_per_day": 2})
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        for _ in range(2):
            assert client.post("/v1/check/url", json={"url": "https://example.org"}).status_code == 200
        blocked = client.post("/v1/check/url", json={"url": "https://example.org"})
    finally:
        del app.dependency_overrides[get_settings]
    assert blocked.status_code == 429
    assert "내일" in blocked.json()["detail"]


def test_ip_limit_applies_across_made_up_install_ids():
    """요청마다 설치 ID를 새로 지어내도 같은 IP라면 IP 한도에서 막힘"""
    from app.config import get_settings

    per_minute = get_settings().rate_limit_ip_per_minute
    for n in range(per_minute):
        c = TestClient(app, headers={"X-Install-Id": f"made-up-{n:04d}"})
        assert c.post("/v1/check/url", json={"url": "https://example.org"}).status_code == 200
    c = TestClient(app, headers={"X-Install-Id": "made-up-last"})
    assert c.post("/v1/check/url", json={"url": "https://example.org"}).status_code == 429
    other_ip = TestClient(app, headers={"X-Install-Id": "made-up-last"}, client=("198.51.100.4", 5000))
    assert other_ip.post("/v1/check/url", json={"url": "https://example.org"}).status_code == 200


def test_limiter_forgets_idle_keys():
    from app.rate_limit import DAY, RateLimiter

    lim = RateLimiter()
    for n in range(50):
        lim.check(f"install:{n}", 20, 300, now=0.0)
    assert len(lim) == 50
    lim.check("install:new", 20, 300, now=DAY + 1)
    lim.sweep(DAY + 1)
    assert len(lim) == 1


def test_check_text_family_impersonation_is_at_least_caution(client):
    """RAG·LLM 없이도 전형적인 가족 사칭 메시지는 '주의' 이상이어야 함 (시나리오 S2)"""
    text = "엄마 나 폰 액정 깨져서 이 번호로 연락해 010-****-5678 급하게 송금할 데가 있어"
    body = client.post("/v1/check/text", json={"text": text, "context": "messenger"}).json()
    assert body["scam_type"] == "impersonation"
    assert body["risk"] in {"caution", "high"}
    assert "112" in " ".join(body["actions"])


def test_check_text_single_weak_signal_stays_low_with_honest_summary(client):
    body = client.post("/v1/check/text", json={"text": "엄마, 오늘 저녁 뭐 먹어?"}).json()
    assert body["risk"] == "low"
    assert body["signals"] == ["가족 호칭"]
    assert "일부" in body["summary"]


def test_check_text_shows_combination_and_link_signals(client):
    """점수에 들어간 조합·링크 근거도 '발견한 신호'에 보여야 함 (가족 호칭 하나만 보이는데 40점이면 이상함)"""
    family = client.post("/v1/check/text", json={"text": "엄마 나 이번 달 30만원만 빌려줄 수 있어?"}).json()
    assert "사기 수법에 자주 함께 나오는 말의 조합" in family["signals"]
    lure = client.post("/v1/check/text", json={"text": "[국민건강보험] 검진 결과 통보서 확인 nhis-check.cc"}).json()
    assert "미끼 문구와 함께 온 낯선 링크" in lure["signals"]
    assert "공식 사이트 주소를 흉내 낸 링크" in lure["signals"]
    assert len(lure["signals"]) == len(set(lure["signals"]))


def test_exported_openapi_is_up_to_date():
    """운영에서는 /openapi.json을 닫으므로 docs/openapi.json이 유일한 명세. 코드와 어긋나면 다시 내보냄"""
    from app.jobs.export_openapi import OUT, render

    assert OUT.read_text(encoding="utf-8") == render(), "uv run python -m app.jobs.export_openapi 를 다시 돌리세요"


def test_privacy_page_matches_the_document(client):
    """웹스토어에 넣는 공개 주소. docs/privacy.md만 고치고 페이지를 다시 만들지 않으면 실패함"""
    from app.jobs.export_privacy import OUT, SOURCE, render

    assert OUT.read_text(encoding="utf-8") == render(), "uv run python -m app.jobs.export_privacy 를 다시 돌리세요"
    page = client.get("/privacy")
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert client.head("/privacy").status_code == 200
    rows = [r for r in SOURCE.read_text(encoding="utf-8").splitlines() if r.startswith("| ") and "---" not in r]
    assert page.text.count("<tr>") == len(rows)
    assert page.text.count("<ul>") == page.text.count("</ul>")
    assert page.text.count("<li>") == page.text.count("</li>")
    assert "**" not in page.text


def test_privacy_markdown_nested_list_and_escape():
    from app.jobs.export_privacy import to_html

    html = to_html("- a\n  - b <x>\n- c\n\n끝")
    assert html.replace("\n", "") == "<ul><li>a<ul><li>b &lt;x&gt;</li></ul></li><li>c</li></ul><p>끝</p>"


def test_rate_limiter_is_thread_safe():
    """동기 의존성은 스레드 풀에서 동시에 불림. 동시에 몰려도 예외 없이 한도만큼만 통과해야 함"""
    from concurrent.futures import ThreadPoolExecutor

    from app.rate_limit import RateLimiter

    lim = RateLimiter()
    now = 1_000_000.0

    def hit(i: int) -> bool:
        if i % 50 == 0:
            lim.sweep(now)
        return lim.check("ip:1.2.3.4", 500, 10_000, now=now)

    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(pool.map(hit, range(5_000)))
    assert sum(results) == 500


def test_oversized_body_is_rejected_before_parsing(client):
    big = "가" * 40_000  # UTF-8로 120KB
    r = client.post("/v1/check/text", json={"text": big}, headers={"X-Install-Id": "test-install-big"})
    assert r.status_code == 413


@pytest.mark.parametrize(
    "unit",
    [
        "1",
        "1만",
        "송장 ",
        "a.",
        "1-",
        "1,",
        "페이",
        "대출 ",
        "수고비 ",
        "문자번호로 전화 ",
        "배송 ",
        "ⓐ",
        "*",
        "카톡 id a ",
        "현금 찾아 ",
    ],
)
def test_long_repetitive_text_is_fast(client, unit):
    # 규칙 정규식이 긴 반복 입력에서 느려지지 않는지. API 한도(2,000자)보다 훨씬 긴 입력으로 규칙만 측정
    import time

    from app.detection.combos import money_request, script_combo, sensitive_request
    from app.detection.masking import hidden_address, mask_text
    from app.detection.text_rules import analyze_text, extract_urls

    start = time.perf_counter()
    hidden_address((unit * 40_000)[:40_000])
    text = mask_text((unit * 40_000)[:40_000])
    script_combo(analyze_text(text), text)
    extract_urls(text)
    money_request(text)
    sensitive_request(text)
    assert time.perf_counter() - start < 3
    assert client.post("/v1/check/text", json={"text": text[:2000]}).status_code == 200


def test_housing_and_call_topics_get_matching_actions(client):
    # 규칙이 못 잡는 집 계약·전화 이야기는 '낮음'이어도 그 주제에 맞는 확인 방법을 알려 줌
    body = client.post(
        "/v1/check/text", json={"text": "선순위 대출 있는데 집값이 높아서 괜찮아요 걱정 마시고 계약하세요"}
    ).json()
    assert "등기부등본" in body["actions"][0]
    text = "딸 목소리로 울면서 전화 왔는데 남자가 바꾸더니 돈 보내라고 경찰 부르면 안 된다고 했어"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert "공식 대표번호" in body["actions"][1]
    body = client.post("/v1/check/text", json={"text": "엄마가 전화로 김치 가지러 오라고 하셨어"}).json()
    assert not any("대표번호" in a for a in body["actions"])


@pytest.mark.parametrize(
    ("text", "first_words"),
    [
        (
            "[○○구청] 고객님 명의 도용 의심 건이 확인되었습니다. 금융자산 보호를 위해 검수 절차가 필요합니다",
            "알려 준 번호 말고",
        ),
        (
            "폰 렌탈 대출 가능합니다. 최신폰 개통하셔서 기계는 저희가 가져가고 현금 바로 지급",
            "내 이름으로 휴대폰을",
        ),
    ],
)
def test_new_tactics_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


@pytest.mark.parametrize(
    ("text", "first_words"),
    [
        ("엘리베이터 관리비 QR 찍었더니 은행 로그인 화면 나오고 OTP까지 입력하래요", "붙어 있는 QR로 돈을 내지"),
        ("친구가 갑자기 상품권 필요하다고 핀번호 보내 달래", "상품권 핀번호를 보내지 마세요"),
    ],
)
def test_qr_and_gift_pin_scams_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


def test_unanswered_llm_question_says_so_without_raising_risk(client):
    """LLM에 물어야 할 돈 요구인데 판정기가 없으면 '낮음'은 두되, 정밀 판정을 못 했다고 알림"""
    body = client.post(
        "/v1/check/text",
        json={"text": "고등학교 단톡방에 친구가 급하게 50만원 빌려 달래서 보냈더니 계정이 털린 거였대"},
    ).json()
    assert body["risk"] == "low"
    assert body["unchecked"] and "돈을 보내 달라는" in body["summary"]
    assert body["unchecked"] is True
    plain = client.post("/v1/check/text", json={"text": "엄마, 오늘 저녁 뭐 먹어?"}).json()
    assert not plain["unchecked"]
    assert plain["unchecked"] is False


@pytest.mark.parametrize(
    ("text", "first_words"),
    [
        (
            "입금 확인 캡처 보내드렸어요 은행 점검 시간이라 30분 뒤에 들어간대요 먼저 발송해 주세요",
            "입금 캡처·영수증은",
        ),
        (
            "콘서트 VIP석 정가에 양도해요 예매처 양도 기능은 막혀서 입금 확인되면 아이디 비번 알려 드릴게요",
            "계정째 넘기는 티켓은",
        ),
    ],
)
def test_fake_deposit_and_account_ticket_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


def test_mail_credential_phishing_gets_its_own_advice(client):
    body = client.post(
        "/v1/check/text",
        json={
            "text": "보안 정책에 따라 비밀번호가 오늘 만료됩니다 "
            "기존 비밀번호와 새 비밀번호를 아래 양식에 입력해 주세요"
        },
    ).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("메일 속 링크·첨부로 로그인하지 마세요")


def test_family_word_alone_does_not_ask_the_llm():
    from app.jobs.evaluate import Example, run

    out = run(
        [
            Example("normal", "엄마 영상통화 좀 받아 봐 손주가 할머니 보고 싶대"),
            Example("impersonation", "아빠가 출장 중에 지갑 잃어버렸다고 처음 듣는 계좌로 넣어 달래"),
        ]
    )
    assert [o.asked_llm for o in out] == [False, True]


def test_link_lure_quoted_without_the_address_asks_the_llm():
    from app.jobs.evaluate import Example, run

    out = run([Example("phishing", "택배가 늦어질 것 같아서요 아래 링크 들어가셔서 간단히 입력만 해 주시면 돼요")])
    assert out[0].asked_llm


@pytest.mark.parametrize(
    ("text", "first_words"),
    [
        (
            "미션 3단계부터는 선결제 미션이라 본인 돈으로 먼저 구매하시고 수수료 포함해서 돌려받는 구조예요",
            "돈을 내지 마세요",
        ),
        ("제 삼촌이 홍콩 거래소 내부자라 이 시간에만 들어가면 무조건 올라요", "내부 정보·수익 보장을"),
    ],
)
def test_side_job_and_insider_tip_scams_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


def test_fake_government_payout_gets_its_own_advice(client):
    text = "고유가 피해지원금 신청 대상자 선정 카드 번호와 유효기간 입력하시면 포인트로 즉시 충전됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("수수료나 카드 번호·주민번호를 보내지 마세요")


@pytest.mark.parametrize(
    ("text", "first_words"),
    [
        (
            "당신의 컴퓨터를 해킹해 웹캠 영상을 확보했다 비트코인 0.05를 보내지 않으면 연락처 전체에 뿌리겠다",
            "해킹·녹화했다는 협박은",
        ),
        (
            "유출 사고 관련 고객센터입니다 피해 확인을 위해 사용 중인 비밀번호를 알려 주시면 조회해 드려요",
            "어떤 기관·회사도",
        ),
    ],
)
def test_extortion_and_password_asks_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


def test_paid_fast_track_gets_its_own_advice(client):
    text = "장기요양 등급 빨리 받게 해 드립니다 심사 담당자 아는 사람 있어서 사례비 50만원이면 됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("등급 심사·입소·검사 순서는")


def test_pet_transit_fee_gets_its_own_advice(client):
    text = "운송 업체에서 항공 케이지 보증금 15만원 요구하네요 도착하면 바로 돌려받으시니까 입금해 주세요"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("운송·검역 중이라며")


def test_refund_fee_gets_its_own_advice(client):
    text = "렌터카 보증금 환불 지연 건 환불 수수료 2만원 입금 확인 후 보증금 30만원 바로 돌려드립니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("보증금·환불금을 돌려주는데")


def test_exam_fraud_gets_its_own_advice(client):
    text = "토익 점수 원하는 만큼 올려 드려요 성적표 발급까지 100만원 선입금"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("시험 문제 유출·점수 조작")


def test_customs_fine_to_personal_account_gets_its_own_advice(client):
    text = "세관에서 고객님 물품이 신고 금액보다 비싸 벌금 18만원이 부과됐습니다 담당 관세사 계좌로 입금 바랍니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("관세·통관 비용은")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("수입 신고에 필요하니 통관부호랑 카드 앞뒤 사진 찍어서 보내 주세요", "high_or_medium"),
        ("카드 앞뒤 사진 보내 달라는 문자는 사기래", "low"),
        ("신분증 앞뒤 사진 찍어서 은행 앱에 올렸어", "low"),
    ],
)
def test_card_photo_ask(client, text, expected):
    risk = client.post("/v1/check/text", json={"text": text}).json()["risk"]
    assert (risk == "low") == (expected == "low")


@pytest.mark.parametrize(
    ("text", "first"),
    [
        ("아이템 판매 대금 출금하려면 보안 수수료 5만원을 먼저 결제하세요", "출금 수수료를 먼저 내지 마세요"),
        ("계정 사려면 문화상품권 핀번호로 30만원어치 먼저 보내 주세요", "상품권 핀번호를 보내지 마세요"),
    ],
)
def test_game_trade_advice(client, text, first):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first)


def test_refund_remote_app_gets_its_own_advice(client):
    text = "음악 스트리밍 해지하시려면 상담원이 화면 공유로 도와드릴게요 팀뷰어 설치하고 접속 번호 알려 주세요"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("원격 앱은 설치하지 말고")


def test_school_fee_and_apk_get_their_own_advice(client):
    for text, first_words in (
        ("방과후 수강료는 이번 학기부터 강사 개인 통장으로 바로 받습니다 농협 302-****-1188", "학교 돈"),
        (
            "가정통신문 확인은 새 학교 알림 앱에서만 가능합니다 아래 파일 받아 설치해 주세요 school_notice.apk",
            "문자로 받은",
        ),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_land_and_lotto_get_their_own_advice(client):
    for text, first_words in (
        ("개발 예정지 토지 지분을 평당 30만원에 나눠 드려요 3년 안에 5배 오른다고 보장합니다", "계약 전에 개발 계획을"),
        ("로또 1등 예상 번호 적중 보장 VIP 회원 가입비 99만원 내시면 매주 보내 드립니다", "로또 번호는"),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_home_service_scams_get_their_own_advice(client):
    for text, first_words in (
        ("펫시터 예약 확정하려면 보험료랑 예약금 먼저 보내 주세요 앱 수수료 아끼려고 직접 거래만 해요", "앱 밖에서"),
        (
            "마지막 특가 PT 50회 반값 오늘만 현금 일시불로 입금하시면 추가 10회 드립니다 계좌는 대표 개인 명의입니다",
            "회원권은",
        ),
        ("이삿날인데 추가 요금 80만원 지금 안 보내 주시면 짐 못 내려 드립니다", "계약서에 없는"),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_overseas_scams_get_their_own_advice(client):
    for text, first_words in (
        (
            "해외에서 들어오는 돈 대신 받아서 전달만 해 주시면 건당 10% 드려요 본인 계좌만 빌려주시면 됩니다",
            "남의 돈을",
        ),
        (
            "은행보다 엔화 환율 훨씬 좋게 해 드려요 원화 먼저 보내 주시면 한 시간 안에 엔화 계좌로 쏴 드립니다",
            "환전·비자",
        ),
        (
            "주한 대사관입니다 체류 기간 위반으로 벌금이 부과되었습니다 오늘 안에 납부하지 않으면 출국 금지됩니다",
            "대사관·출입국",
        ),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_home_access_and_child_scams_get_their_own_advice(client):
    for text, first_words in (
        ("택배 기사입니다 부재중이라 공동현관 비밀번호랑 도어락 번호 알려 주시면 안에 넣어 둘게요", "택배·관리실은"),
        ("어머님 아이가 학교 앞에서 다쳐서 병원으로 데려가는 중이에요 아이 이름과 생년월일 보내 주세요", "아이 학교"),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_wallet_seed_scam_gets_its_own_advice(client):
    text = "지갑 동기화 오류가 발생했습니다 복구 문구 12단어를 입력하시면 자산이 정상 복구됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("복구 문구·개인키는"), body["actions"]


def test_sns_account_scam_gets_its_own_advice(client):
    text = "인스타그램 공식 인증 배지 발급 대상으로 선정되셨습니다 심사비 5만원 결제 후 배지가 활성화됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("문자·DM 속 링크로 로그인하지"), body["actions"]


def test_arrears_scam_gets_its_own_advice(client):
    text = "지방세 미납 안내 재산세 48만원을 담당자 김주무관 계좌로 이체하시면 가산금이 면제됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("공공요금·세금은"), body["actions"]


def test_car_takeover_scam_gets_its_own_advice(client):
    text = "명의 이전 없이 그냥 타시면 됩니다 서류 필요 없고 현금 800만원에 넘겨요"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("명의를 넘기기 전에는"), body["actions"]


def test_sangjo_and_full_prepay_scams_get_their_own_advice(client):
    for text, first_words in (
        (
            "가입하신 상조 회사가 폐업해서 저희가 인수했습니다 계약 이관 비용 35만원 납부하셔야 보장이 유지됩니다",
            "문자를 보고 이관 비용을",
        ),
        ("스드메 패키지 오늘까지만 반값이에요 전액 선입금하셔야 이 가격 확정됩니다", "오늘만 싸다며"),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_resale_and_win_fee_scams_get_their_own_advice(client):
    for text, first_words in (
        ("감정 통과됐습니다 판매하시려면 정품 보증서 발급비 8만원 입금 후 대금 지급됩니다", "진짜 매입"),
        ("한정판 스니커즈 응모 당첨 수령 확인비 1만원 결제 후 발송됩니다", "당첨 상품을"),
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith(first_words), body["actions"]


def test_home_repair_scams_get_their_own_advice(client):
    for text in (
        "에어컨 설치 기사입니다 자재비 20만원 먼저 제 계좌로 보내 주셔야 배관 들고 갑니다",
        "착공 전에 공사비 전액 현금으로 주시면 15% 빼 드릴게요 계약서는 나중에 써요",
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith("관리사무소·가스·설치 기사는"), body["actions"]


def test_account_pin_and_full_rrn_asks_get_password_advice(client):
    for text in (
        "여론조사 응답 감사합니다 사례금 3만원 입금을 위해 계좌번호와 계좌 비밀번호를 회신해 주세요",
        "통계청 가계 조사원입니다 가구원 주민등록번호 전체와 월 소득을 이 번호로 문자 회신 바랍니다",
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text


def test_accident_settlement_scams_get_their_own_advice(client):
    for text in (
        "보험 처리하시면 할증 붙으니까 그냥 현금 50만원 합의하시죠 지금 이 계좌로 보내 주세요",
        "어젯밤 대리기사입니다 운전 중 사이드미러 깨졌어요 수리비 30만원 보내 주시면 처리해 드릴게요",
    ):
        body = client.post("/v1/check/text", json={"text": text}).json()
        assert body["risk"] != "low", text
        assert body["actions"][0].startswith("사고 합의는"), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "대한항공 KE1201 12월 30일 김포 출발 탑승수속은 24시간 전부터 가능합니다. www.koreanair.com",
        "이거 봐봐 진짜 웃겨 https://www.youtube.com/watch?v=abc123",
        "[우체국] 등기우편물이 12월 29일 도착 예정입니다. 부재 시 우편함의 안내문을 확인해 주세요. 문의 1588-1300",
        "[근로복지공단] 신청하신 서류가 접수되었습니다. 처리 결과는 문자로 안내드립니다. 1588-0075",
    ],
)
def test_ordinary_notices_are_not_marked_unchecked(client, text):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert (body["risk"], body["unchecked"]) == ("low", False)


@pytest.mark.parametrize(
    "text",
    [
        "이거 봐봐 https://www.youtube.com/redirect?q=https%3A%2F%2Fevil-prize.top",
        "이거 봐봐 koreanair.com.event-gift.top/a",
        "설문 부탁해요 https://docs.google.com/forms/d/1abcd",
    ],
)
def test_links_behind_known_names_still_need_a_look(client, text):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low" or body["unchecked"]


@pytest.mark.parametrize(
    ("text", "unchecked"),
    [
        ("건강검진 결과 이상 소견이 있습니다. 상세 내용 앱 설치 후 확인 바랍니다", True),
        ("은행 앱 설치했는데 로그인이 안 돼", False),
    ],
)
def test_being_told_to_install_an_app_is_not_called_clear(client, text, unchecked):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert (body["risk"], body["unchecked"]) == ("low", unchecked)


def test_summary_and_advice_fit_the_scam():
    """'사칭' 유형이라도 가족 이야기가 아니면 가족 사칭 안내를 주지 않음"""
    from app.checks.advice import situation

    none = frozenset()
    for text, word in [
        ("서울중앙지검 수사관입니다. 고객님 명의 계좌가 불법자금에 쓰였습니다", "수사기관"),
        ("딸 납치했다. 경찰에 알리면 다친다", "협박"),
        ("저금리 대환대출 승인 가능하십니다. 기존 대출금 먼저 상환하세요", "대출"),
        ("코인으로 하루에 200만원 벌어요 오빠도 같이 해요", "투자"),
        ("하루 30분 재택 부업 건당 3천원 지급", "일자리"),
        ("급여 계좌 등록하려면 체크카드를 퀵으로 보내주세요", "통장이나 카드"),
        ("회사 대표입니다 기프트카드 사서 번호 보내주세요", "회사 사람"),
        ("고객센터입니다 인증번호 6자리를 불러주세요", "다른 사람이나 회사"),
    ]:
        assert word in situation(text, "impersonation", none)[0], text
    # 가족 사칭은 원래 안내를 씀 (회사·카드 낱말이 섞여도)
    assert situation("엄마 나 폰 고장났어 회사 대표님이 급하대", "impersonation", frozenset({"PHONE_BROKEN"})) is None
    assert situation("여보 지인 폰인데 50만원만 보내줘", "impersonation", none) is None
    # 중고거래·가짜 안내는 유형 안내가 먼저
    assert situation("포토카드 양도해요 택배비 먼저 이체해 주세요", "secondhand", none) is None
    assert situation("카드 배송 예정입니다 신청 안 했으면 대표번호로", "phishing", none) is None


@pytest.mark.parametrize(
    ("text", "word", "action"),
    [
        ("급하게 돈 좀 빌려줄 수 있어?", "돈을 보내", "원래 알던 번호로 전화"),
        ("이거 봐봐 https://abcshop.kr/item/3", "링크", "모르면 링크를 누르지"),
        ("상세 내용 앱 설치 후 확인 바랍니다", "앱을 설치", "공식 홈페이지"),
    ],
)
def test_undecided_text_says_what_to_check(client, text, word, action):
    """모르는 사람이 보낸 링크에는 '원래 알던 번호로 확인하세요' 말고 그 상황에 맞는 안내"""
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["unchecked"] and body["risk"] == "low"
    assert word in body["summary"] and action in body["actions"][0]


@pytest.mark.parametrize(
    ("text", "summary", "action"),
    [
        ("당신 비밀을 알고 있다 배우자에게 알리기 전에 연락해라", "협박", "답장하지 마세요"),
        ("교수님이 추천하신 종목 내일 상한가 갑니다. 무료 체험방 자리 세 개 남았어요", "투자", "들어가지 마세요"),
        ("나 인스타 투표하는데 너한테 간 코드 6자리 좀 알려줘", "계정을 빼앗는", "코드는 누구에게도"),
        ("계정 먼저 넘겨주시면 확인하고 바로 입금할게요 저 거래 많이 했어요", "계정이나 아이템", "은행 앱에서 확인"),
        ("로또 사이트 회비 환불해 드립니다. 손실 보상은 코인으로만 가능합니다", "환불이나 보상", "코인으로"),
        (
            "안녕하세요 오빠 앞전에 관리해드렸던 민아예요 이제 여기로 모실게요 민아쉼터.com",
            "성인 광고",
            "연락하지 마세요",
        ),
    ],
)
def test_advice_follows_the_trick_the_rule_found(client, text, summary, action):
    """협박에 '대표번호로 확인하세요', 링크 없는 종목 추천에 '링크를 누르지 마세요'가 나오지 않음"""
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert summary in body["summary"]
    assert action in body["actions"][0]


@pytest.mark.parametrize("bad", ["http://[", "http://[::1", "http://a]b/", "http://\u2100.com/", "\\ud83d", "\\u0000"])
def test_broken_links_and_half_characters_do_not_stop_the_check(client, bad):
    """깨진 주소나 반쪽 이모지가 끼어도 검사가 500으로 실패하지 않음 (검사 회피 방지)"""
    headers = {"Content-Type": "application/json"}
    scam = "엄마 나 폰 고장나서 친구 폰이야. 급하게 이 계좌로 100만원만 보내줘"
    r = client.post("/v1/check/text", content=f'{{"text": "{scam} {bad}"}}'.encode(), headers=headers)
    assert r.status_code == 200 and r.json()["risk"] != "low"
    assert client.post("/v1/check/url", content=f'{{"url": "{bad}"}}'.encode(), headers=headers).status_code == 200
    for target in ("url", "text"):
        body = f'{{"kind": "false_positive", "target": "{target}", "input": "{bad}"}}'
        assert client.post("/v1/feedback", content=body.encode(), headers=headers).status_code == 202


def test_check_continues_when_the_database_stops(client):
    """DB가 멈춰도 규칙으로 판정하고, 위험 목록을 못 본 결과는 1분만 재사용함"""
    from contextlib import contextmanager

    from psycopg_pool import PoolTimeout

    from app import services
    from app.stores.blocklist import PostgresBlocklistStore
    from app.stores.reports import PostgresReportStore

    class DeadPool:
        @contextmanager
        def connection(self):
            raise PoolTimeout("stopped")
            yield

    services.blocklist = PostgresBlocklistStore(DeadPool())
    services.reports = PostgresReportStore(DeadPool())
    r = client.post("/v1/check/url", json={"url": "https://naevr.com/login"})
    assert r.status_code == 200 and r.json()["risk"] != "low"
    left = [expires - time.time() for expires, _ in services.cache._store.values()]
    assert len(left) == 1 and left[0] <= 60
    body = {"text": "엄마 나 폰 고장났어 급하게 돈 보내줘 bit.ly/3x", "identifier_hashes": ["a" * 64]}
    assert client.post("/v1/check/text", json=body).status_code == 200


def test_ipv6_addresses_in_one_network_share_a_limit():
    from app.rate_limit import ip_key

    assert ip_key("2001:db8:1:2::1") == ip_key("2001:db8:1:2:ffff::9") != ip_key("2001:db8:1:3::1")
    assert ip_key("::ffff:1.2.3.4") == ip_key("1.2.3.4") == "1.2.3.4"
    assert ip_key("testclient") == "testclient"


def test_threat_to_spread_a_recording(client):
    def risk(text):
        return client.post("/v1/check/text", json={"text": text}).json()["risk"]

    assert risk("영상통화 녹화본 가지고 있습니다. 지인들한테 뿌리기 전에 연락 주세요") != "low"
    assert risk("청첩장 사진 친구들한테 뿌리기 전에 오타 있나 봐줘") == "low"
    assert risk("행사 영상 퍼뜨리기 전에 자막 한 번 더 확인하자") == "low"


@pytest.mark.parametrize(
    ("text", "action"),
    [
        (
            "콘서트 티켓 양도합니다 정가에 드려요 카톡 아이디 tick2026 으로 연락주세요 입금 순서대로 보내드려요",
            "먼저 입금하지 마세요",
        ),
        (
            "[해외결제] 899,000원 승인완료 (AMAZON) 본인 아닐 경우 고객센터 1588-0000 으로 즉시 연락바랍니다",
            "개인정보를 보내지 마세요",
        ),
        ("공모주 청약 대행 해드려요 증거금 저희 계좌로 보내주시면 배정 물량 2배 보장", "수익을 장담하는 투자"),
    ],
)
def test_no_link_advice_without_link(client, text, action):
    """링크가 없는 글에는 링크 안내 대신 돈·정보를 보내지 말라는 안내"""
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert any(action in a for a in body["actions"]), body["actions"]
    assert not any("링크" in a for a in body["actions"]), body["actions"]


def test_every_advice_line_says_what_to_do():
    """확장은 안내에서 '~하세요' 문장을 굵게 먼저 보여 줌. 설명만 있는 안내는 할 일이 보이지 않음"""
    from app.checks import advice as p

    lines = [a for actions in [*p.ACTIONS.values(), *p.TOPIC_ACTIONS.values()] for a in actions]
    lines += [a for _, actions in p.NO_LINK.values() for a in actions]
    lines += [a for *_, actions in [*p.SITUATIONS, *p.CODE_SITUATIONS, p.OTHER_IMPERSONATION] for a in actions]
    lines += p.SPAM_ACTIONS
    assert [a for a in lines if not re.search(r"세요(\.|$)", a)] == []
