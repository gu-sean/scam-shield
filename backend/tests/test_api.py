import pytest
from fastapi.testclient import TestClient

from app import services
from app.blocklist import Entry
from app.main import app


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
    """확장은 http(s)만 보내지만, 다른 클라이언트가 보낸 이상한 주소로 500이 나면 안 된다."""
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
    """번호 원문이 해시 자리에 들어오면 받지 않는다 (확장 버그로 원문이 새는 것을 서버에서도 막는다)."""
    res = client.post("/v1/check/text", json={"text": "안녕", "identifier_hashes": ["01012345678"]})
    assert res.status_code == 422


def test_check_text_rejects_long_input(client):
    res = client.post("/v1/check/text", json={"text": "가" * 2001})
    assert res.status_code == 400


def test_rate_limit_returns_429(client):
    for _ in range(20):
        client.post("/v1/check/url", json={"url": "https://example.org"})
    assert client.post("/v1/check/url", json={"url": "https://example.org"}).status_code == 429


def test_ip_limit_applies_across_made_up_install_ids():
    """요청마다 설치 ID를 새로 지어내도 같은 IP라면 IP 한도에서 막힌다."""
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
    """RAG·LLM 없이도 전형적인 가족 사칭 메시지는 '주의' 이상이어야 한다 (시나리오 S2)."""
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
    """점수에 들어간 조합·링크 근거도 '발견한 신호'에 보여야 한다 (가족 호칭 하나만 보이는데 40점이면 이상하다)."""
    family = client.post("/v1/check/text", json={"text": "엄마 나 이번 달 30만원만 빌려줄 수 있어?"}).json()
    assert "사기 수법에 자주 함께 나오는 말의 조합" in family["signals"]
    lure = client.post("/v1/check/text", json={"text": "[국민건강보험] 검진 결과 통보서 확인 nhis-check.cc"}).json()
    assert "미끼 문구와 함께 온 낯선 링크" in lure["signals"]
    assert "공식 사이트 주소를 흉내 낸 링크" in lure["signals"]
    assert len(lure["signals"]) == len(set(lure["signals"]))


def test_exported_openapi_is_up_to_date():
    """운영에서는 /openapi.json을 닫으므로 docs/openapi.json이 유일한 명세다. 코드와 어긋나면 다시 내보낸다."""
    from app.jobs.export_openapi import OUT, render

    assert OUT.read_text(encoding="utf-8") == render(), "uv run python -m app.jobs.export_openapi 를 다시 돌리세요"


def test_rate_limiter_is_thread_safe():
    """동기 의존성은 스레드 풀에서 동시에 불린다. 동시에 몰려도 예외 없이 한도만큼만 통과해야 한다."""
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


@pytest.mark.parametrize("unit", ["1", "1만", "송장 ", "a.", "1-"])
def test_long_repetitive_text_is_fast(client, unit):
    # 규칙 정규식이 긴 반복 입력에서 느려지지 않는지. API 한도(2,000자)보다 훨씬 긴 입력으로 규칙만 잰다
    import time

    from app.detection.masking import mask_text
    from app.detection.text_rules import (
        analyze_text,
        extract_urls,
        money_request,
        script_combo,
        sensitive_request,
    )

    text = mask_text((unit * 40_000)[:40_000])
    start = time.perf_counter()
    script_combo(analyze_text(text), text)
    extract_urls(text)
    money_request(text)
    sensitive_request(text)
    assert time.perf_counter() - start < 3
    assert client.post("/v1/check/text", json={"text": text[:2000]}).status_code == 200


def test_housing_and_call_topics_get_matching_actions(client):
    # 규칙이 못 잡는 집 계약·전화 이야기는 '낮음'이어도 그 주제에 맞는 확인 방법을 알려 준다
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
            "문자나 전화가 알려 준",
        ),
        (
            "폰 렌탈 대출 가능합니다. 최신폰 개통하셔서 기계는 저희가 가져가고 현금 바로 지급",
            "휴대폰 렌탈·개통을 대가로",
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
        ("엘리베이터 관리비 QR 찍었더니 은행 로그인 화면 나오고 OTP까지 입력하래요", "붙어 있는 QR 대신"),
        ("친구가 갑자기 상품권 필요하다고 핀번호 보내 달래", "상품권 핀번호를 보내는 것은"),
    ],
)
def test_qr_and_gift_pin_scams_get_their_own_advice(client, text, first_words):
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith(first_words)


def test_unanswered_llm_question_says_so_without_raising_risk(client):
    """LLM에 물어야 할 돈 요구인데 판정기가 없으면 '낮음'은 두되, 정밀 판정을 못 했다고 알린다."""
    body = client.post(
        "/v1/check/text",
        json={"text": "고등학교 단톡방에 친구가 급하게 50만원 빌려 달래서 보냈더니 계정이 털린 거였대"},
    ).json()
    assert body["risk"] == "low"
    assert "정밀 판정" in body["summary"]
    plain = client.post("/v1/check/text", json={"text": "엄마, 오늘 저녁 뭐 먹어?"}).json()
    assert "정밀 판정" not in plain["summary"]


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
    assert body["actions"][0].startswith("메일 속 링크·첨부로 로그인하지 말고")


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
            "먼저 돈을 내게 하는",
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
    assert body["actions"][0].startswith("정부 지원금·환급금은 수수료를 받지 않고")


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
        ("아이템 판매 대금 출금하려면 보안 수수료 5만원을 먼저 결제하세요", "묶인 돈을 출금하려면"),
        ("계정 사려면 문화상품권 핀번호로 30만원어치 먼저 보내 주세요", "상품권 핀번호를 보내는 것은"),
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
    assert body["actions"][0].startswith("구독 해지·환불은")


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
        ("개발 예정지 토지 지분을 평당 30만원에 나눠 드려요 3년 안에 5배 오른다고 보장합니다", "땅값 상승을"),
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
    assert body["actions"][0].startswith("인증 배지·저작권"), body["actions"]


def test_arrears_scam_gets_its_own_advice(client):
    text = "지방세 미납 안내 재산세 48만원을 담당자 김주무관 계좌로 이체하시면 가산금이 면제됩니다"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("공공요금·세금은"), body["actions"]


def test_car_takeover_scam_gets_its_own_advice(client):
    text = "명의 이전 없이 그냥 타시면 됩니다 서류 필요 없고 현금 800만원에 넘겨요"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] != "low"
    assert body["actions"][0].startswith("리스·할부 승계는"), body["actions"]


def test_sangjo_and_full_prepay_scams_get_their_own_advice(client):
    for text, first_words in (
        (
            "가입하신 상조 회사가 폐업해서 저희가 인수했습니다 계약 이관 비용 35만원 납부하셔야 보장이 유지됩니다",
            "상조 회사",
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
