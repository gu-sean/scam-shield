"""기관 사칭·대출 빙자·중고거래 추가 입금·스미싱 미끼 문자 규칙. 사례 검색 없이 규칙만으로 판정함"""

import pytest

from app.detection.text_rules import analyze_text, extract_urls


def codes(text: str) -> set[str]:
    return {s.code for s in analyze_text(text)}


def check(client, text: str) -> dict:
    return client.post("/v1/check/text", json={"text": text}).json()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("서울중앙지검 수사관입니다. 고객님 명의 계좌가 범죄에 연루되어", {"INSTITUTION_CLAIM", "CRIME_INVOLVED"}),
        ("자산 보호를 위해 안전계좌로 이체하셔야 합니다", {"SAFE_ACCOUNT"}),
        ("정부지원 저금리 대환대출 대상자로 선정되셨습니다", {"LOAN_BAIT"}),
        ("기존 대출 상환 후 신청 가능합니다", {"LOAN_REPAY_FIRST"}),
        ("기존 대출금 300만원을 먼저 이 계좌로 입금해 주세요", {"LOAN_REPAY_FIRST"}),
        ("안전결제로 거래할게요. 이 링크로 결제해주세요", {"FAKE_SAFE_PAY"}),
        ("수수료 때문에 추가 입금 필요합니다", {"EXTRA_FEE"}),
        ("시세보다 비싸게 사드릴게요 입금은 제 사촌 명의로 먼저 보낼게요", {"OVERPRICE", "THIRD_PARTY_DEPOSIT"}),
        ("[국제발신] 고객님 택배 주소지 불명으로 반송 예정입니다", {"OVERSEAS_SENDER", "PARCEL_NOTICE"}),
        ("[교통민원24] 과태료 미납 통지서가 발송되었습니다", {"GOV_NOTICE", "PARCEL_NOTICE"}),
        ("개인정보 유출 피해보상 대상입니다", {"REWARD_BAIT"}),
        ("모바일 부고장 삼가 고인의 명복을 빕니다", {"EVENT_INVITE"}),
    ],
)
def test_new_rules_fire(text, expected):
    assert expected <= codes(text)


@pytest.mark.parametrize(
    "text",
    [
        "서울중앙지검 수사관입니다. 고객님 명의 계좌가 범죄에 연루되어 안전계좌로 이체하셔야 합니다",
        "정부지원 저금리 대환대출 대상자로 선정되셨습니다. 기존 대출 상환 후 신청 가능합니다",
        "안전결제로 거래할게요. 이 링크로 결제해주시면 바로 발송합니다",
        "택배거래만 가능해요. 선입금 해주시면 바로 보내드릴게요. 수수료 때문에 추가 입금 필요합니다",
        "남은 달러 팔아요 시세보다 비싸게 사드릴게요 입금은 제 사촌 명의로 먼저 보낼게요",
        "[국제발신] 고객님 택배 주소지 불명으로 반송 예정입니다. 주소 확인 http://cj-deliv.top/a",
        "[교통민원24] 과태료 미납 통지서가 발송되었습니다. 확인 바랍니다 https://efine-gov.cc",
        "모바일 부고장 삼가 고인의 명복을 빕니다 장례식장 안내 http://bugo.link/x",
        "고객님 개인정보 유출 피해보상 대상입니다. 보상금 신청 링크 https://refund-kr.xyz",
    ],
)
def test_scam_messages_reach_caution_without_case_search(client, text):
    body = check(client, text)
    assert body["risk"] in ("caution", "high"), body


@pytest.mark.parametrize(
    "text",
    [
        "오늘 저녁 7시에 회의실에서 봐요",
        "택배 잘 받었어 고마워! 다음에 밥 살게",
        "엄마 나 오늘 늦어 저녁 먼저 먹어",
        "중고로 산 자전거 상태 좋네요 감사합니다",
        "검찰 조사 결과 기사 봤어? 꽤 길게 나왔더라",
        "대출 상환 다 했다! 이제 홀가분해",
        "CJ대한통운 배송조회 https://www.cjlogistics.com/ko/tool/parcel/tracking",
        "친구 청첩장 받았어 다음 달에 결혼한대",
        "안전결제로 살게요 번개장터 앱에서 결제 버튼 누를게요",
    ],
)
def test_everyday_messages_stay_low(client, text):
    body = check(client, text)
    assert body["risk"] == "low", body


def test_official_link_is_not_a_lure(client):
    body = check(client, "택배 배송 조회 https://www.cjlogistics.com/ko/tool/parcel/tracking")
    assert body["risk"] == "low"
    assert "LURE_LINK" not in body.get("signals", [])


def test_family_money_request_with_call_offer_is_not_a_script():
    """가족이 '저녁에 전화할게'라며 돈을 부탁하면 사칭 대본으로 보지 않음. 폰 고장 핑계가 있으면 여전히 대본임"""
    from app.detection.combos import script_combo
    from app.detection.text_rules import analyze_text

    honest = "엄마 이번 달 30만원만 보내줄 수 있어? 저녁에 전화할게"
    assert not script_combo(analyze_text(honest), honest)
    scam = "엄마 나 폰 고장나서 30만원만 보내줄 수 있어? 나중에 전화할게"
    assert script_combo(analyze_text(scam), scam)


def test_buyer_asking_for_safe_pay_link_is_not_flagged():
    from app.detection.text_rules import analyze_text

    assert "FAKE_SAFE_PAY" not in {s.code for s in analyze_text("안전결제 링크 보내주시면 결제할게요")}
    assert "FAKE_SAFE_PAY" in {s.code for s in analyze_text("안전결제 링크 보내드릴게요 여기서 결제하세요")}


@pytest.mark.parametrize(
    "text",
    [
        "여보 나 회의 중이라 전화 못 받아 문화상품권 5만원권 10장 사서 번호 찍어 보내줘",
        "아들 엄마 폰 고장나서 문자해 통장 비번 좀 알려줄래",
        "구매하실 분 여기 말고 라인으로 대화해요 앱 수수료 때문에요",
        "제가 해외 출장 중이라 직접 못 만나요 계약금 30% 먼저 보내주세요",
        "티켓 양도합니다 입금 먼저 해주시면 예매번호 보내드려요 먼저 입금하신 분께 드립니다",
        "상품권 팔아요 카톡 아이디 gift777 로 연락주세요 선입금 필수",
    ],
)
def test_holdout5_scripts_are_combos(text):
    """다섯 번째 홀드아웃에서 놓쳤던 말투 (호칭 '여보', 비밀번호 요구, 수수료 핑계, 직접 못 만남, 선착순 입금)"""
    from app.detection.combos import script_combo
    from app.detection.text_rules import analyze_text

    assert script_combo(analyze_text(text), text)


def test_fee_before_refund_is_extra_fee():
    from app.detection.text_rules import analyze_text

    codes = {s.code for s in analyze_text("에스크로 계좌에 묶여 있어 해제 수수료 5만원 입금 후 자동 환불됩니다")}
    assert "EXTRA_FEE" in codes
    assert "EXTRA_FEE" not in {s.code for s in analyze_text("안전결제 수수료 누가 내요? 반반 할까요?")}


def test_pay_then_ship_needs_delivery_only():
    from app.detection.combos import script_combo
    from app.detection.text_rules import analyze_text

    scam = "스위치 급처합니다 지방이라 택배만 가능해요 입금하시면 오늘 바로 발송"
    honest = "계좌번호 보내드릴게요 입금하시면 바로 발송할게요 송장 나오면 알려드릴게요"
    assert script_combo(analyze_text(scam), scam)
    assert not script_combo(analyze_text(honest), honest)


def test_safe_pay_refusal_with_transfer_only_reaches_caution():
    from app.detection.combos import script_combo
    from app.detection.text_rules import analyze_text

    # 실제 중고나라 글에서 반복해 본 틀 (문구는 바꿔 적음)
    scam = "그래픽카드 팝니다 직거래 부산 안심안해요 택배가능 이체받아요"
    refuse_only = "갤럭시탭 팝니다 안전거래는 안 해요 직거래만 합니다"
    honest = "안전결제 가능합니다 택배비 별도 계좌이체도 됩니다"
    hits = {h.code for h in analyze_text(scam)}
    assert "SAFE_PAY_REFUSAL" in hits
    assert script_combo(analyze_text(scam), scam)
    assert not script_combo(analyze_text(refuse_only), refuse_only)
    assert "SAFE_PAY_REFUSAL" not in {h.code for h in analyze_text(honest)}


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("이번 주 추천 종목 수익률 300% 보장 VIP방 입장비만 보내주시면 초대해 드려요", "PROFIT_GUARANTEE"),
        ("하루 1시간 쇼핑몰 구매 대행 후 원금+수수료 환급", "TASK_SCAM"),
        ("제가 보내드리는 사이트에서 주문서 작성해 주세요", "ORDER_SITE"),
        ("소액결제 495,000원 승인 완료 결제 취소는 아래에서", "PAYMENT_CANCEL"),
        ("신용점수 올리는 작업 후 승인 가능하니 작업비 먼저 처리 부탁드립니다", "UPFRONT_FEE"),
        ("개통 확인용으로 오빠 신분증 사진이 필요하대 보내줄 수 있어?", "AUTH_CODE"),
    ],
)
def test_holdout6_patterns(text, code):
    from app.detection.text_rules import analyze_text

    assert code in {s.code for s in analyze_text(text)}


@pytest.mark.parametrize(
    "text",
    [
        "원금 보장되는 예금 상품이라 안전해 은행에서 들었어",
        "보내드리는 링크에서 회의 자료 작성해 주세요",
        "이번 달 수익률 12% 나왔어 대박",
        "리뷰 작성하면 포인트 준대 쿠팡에서",
        "결제 완료됐는데 취소는 앱에서 하면 돼?",
        "대출 심사 결과 나왔어 승인됐대",
    ],
)
def test_holdout6_rules_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # holdout7에서 놓친 틀을 문구만 바꿔 다시 쓴 것
        "아빠 나 폰 물에 빠뜨려서 노트북으로 문자 보내 부탁 하나만 들어줄 수 있어?",
        "고모 저 수진이에요 번호 새로 저장해 주세요 급한 부탁 하나만 할게요",
        "실장님 지시로 연락드려요 오늘 마감이라 개인 계좌로 먼저 처리 부탁드립니다",
        "택배 보냈습니다 운송장 사진 보내드려요 나머지 대금 입금해 주세요",
        "결제하셨는데 판매자 인증이 안 돼서 대금이 보류됐대요 링크에서 인증해 주세요",
        "앱 채팅이 자꾸 오류나서요 문자로 계좌 드릴게요 입금해 주시면 바로 보낼게요",
        "[OO카드] 고객님 해외 결제 승인 $1,250 본인 결제가 아닐 경우 고객센터 02-000-0000",
        "보험 환급금 지급 대상이십니다 신분증 사진 보내주시면 처리해 드려요",
    ],
)
def test_holdout7_scripts_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 나 폰 물에 빠뜨려서 서비스센터 왔어 저녁에 집 전화로 할게",
        "언니 부탁 하나만 해도 돼? 내일 우리 애 좀 봐줘",
        "송장번호 1234 입니다 물건 받으시면 구매확정 해주세요",
        "카드 대금이 묶여서 이번 달 결제가 늦어졌어",
        "개인 계좌로 회비 받아도 되나 총무님한테 물어봐야겠다",
        "포인트 소멸 전에 쓰라고 문자 왔더라 마트 가자",
        "채팅이 자꾸 끊겨서 앱 재설치 했어요 다시 말씀해 주세요",
        "환급 처리 완료되었다고 홈택스에 떴어",
        # 진짜 카드사 알림은 앱에서 확인하라고 함
        "[신한카드] 김*수님 카드 발급 완료 본인이 신청하지 않으셨다면 신한카드 앱에서 확인 바랍니다",
    ],
)
def test_holdout7_rules_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_smishing_tlds_money_and_delivery():
    from app.detection.text_rules import extract_urls

    assert extract_urls("받기 kakao-pay.money/r") == ["kakao-pay.money/r"]
    assert extract_urls("조회 cj-parcel.delivery") == ["cj-parcel.delivery"]


@pytest.mark.parametrize(
    "text",
    [
        "자기야 나 해외 파병 중이라 연락이 늦었어 휴가비가 모자라서 조금만 도와줄 수 있어?",
        "아드님 회사 동료인데요 대신 연락드렸어요 급히 처리할 게 있어서 계좌 알려드릴게요",
        "백화점 상품권 반값에 팝니다 입금 먼저 해주시면 바로 핀번호 보내드려요",
        "뮤지컬 티켓 양도합니다 선입금 필수예요",
        "라인으로 연락주세요 거기서 거래 진행할게요",
        "미납 수수료 처리 후 정산됩니다 담당자 계좌로 입금 부탁드려요",
        "아빠 나 폰 고장나서 임시폰이야 부탁할 게 있어",
    ],
)
def test_combo_variants_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "우리 삼촌 군의관이었어 지금은 병원 개원했대",
        "남편분이 회의 중이라 제가 대신 연락드렸어요 저녁 약속 7시로 미뤄도 될까요",
        "반값택배로 보내드릴게요 입금 먼저 해주시면 접수할게요",
        "카톡으로 연락주세요 거기서 사진 더 보내드릴게요",
        "보험 상담사님 계좌가 아니라 보험사 가상계좌로 내는 거래",
        "언니 부탁할 게 있어 이번 주말에 시간 돼?",
    ],
)
def test_combo_variants_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # holdout8에서 놓친 틀을 문구만 바꿔 다시 쓴 것
        "[관세청] 직구 물품 세관 보류 관세 미납 납부하기 unipass-pay.online",
        "축하드립니다 신규 코인 에어드랍 대상자 지갑 연결 후 받기 drop-event.app",
        "[SKT] 요금 이중 출금 확인 환불 계좌 등록 바랍니다 skt-pay.info",
        "검찰청 수사관입니다 고객님 통장이 불법 도박 자금에 이용된 정황이 있습니다",
        "이사님 거래처 입금 계좌가 변경됐다고 합니다 오늘 새 계좌로 송금해 주셔야 합니다",
        "삼촌이야 카톡 해킹당해서 새로 만들었어 지금 통화가 안돼 부탁 하나만",
        "명품 지갑 정품입니다 직접 만나긴 어렵고 택배만 가능해요 입금하시면 바로 발송",
        "원룸 매물 집주인이 해외라 직접 못 보여드려요 가계약금 먼저 넣으시면 계약 진행합니다",
        "정산이 막혀서 보증금 입금하면 풀린대요 대신 넣어주시면 바로 돌려드릴게요",
        "Hello dear, I'm a UN peacekeeping officer. Please pay the customs fee to receive my package",
    ],
)
def test_holdout8_scripts_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "회사 급여 계좌 변경됐어 다음 달부터 새 계좌로 들어온대",
        "엄마 폰 잃어버려서 아빠 폰으로 연락한대 저녁에 같이 대리점 가기로 했어",
        "관세 납부하라고 유니패스에서 알림 왔어 3만원 나왔네",
        "공모주 청약 넣었어? 이번 건 경쟁률 엄청 높대",
        "이중 결제돼서 카드사에 환불 요청했어",
        "직거래는 어렵고 반값택배만 돼요 안전결제 가능해요",
        "가계약금 넣기 전에 등기부등본 꼭 확인하세요",
        "지금 통화가 안 돼 회의 중이야 나중에 전화할게",
    ],
)
def test_holdout8_rules_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_eoryeop_syllable_is_matched():
    # '어렵'은 '어려'와 다른 음절이라 따로 넣어야 함 ("만나긴 어렵고")
    from app.detection.text_rules import analyze_text

    assert "DELIVERY_ONLY" in {s.code for s in analyze_text("직접 만나긴 어렵고 택배로 보내요")}
    assert "DELIVERY_ONLY" in {s.code for s in analyze_text("직거래는 어렵습니다")}


def test_apple_airdrop_is_not_coin_lure():
    from app.detection.text_rules import analyze_text

    assert "INVEST_LURE" not in {s.code for s in analyze_text("아이폰 사진 잘 찍히고 에어드랍 잘되고 기스 없어요")}
    assert "INVEST_LURE" in {s.code for s in analyze_text("신규 코인 에어드랍 당첨 지갑 연결 후 수령")}


@pytest.mark.parametrize(
    "text",
    [
        # holdout9에서 놓친 틀을 문구만 바꿔 다시 쓴 것
        "아버님 따님 저희가 데리고 있습니다 경찰에 신고하면 큰일 납니다",
        "엄마 나 붙잡혀 있어 돈 보내야 풀어준대",
        "We recorded you through your webcam. Pay 0.1 bitcoin to the wallet below",
        "영상 다 가지고 있고 연락처 확보했습니다 돈 안 보내면 다 뿌립니다",
        "사장님 OO부대 보급관입니다 단체 주문인데 저희 거래처 물품을 대신 구매해 주시면 같이 결제하겠습니다",
        "[불법주차] 단속 안내 QR코드로 과태료 조회 및 납부",
        "[이벤트] 경품 추첨 당첨 배송지 입력 후 수령 gift-win.top",
        "아이폰 판매해요 판매자 인증 링크 먼저 확인해 주세요",
        "결제 오류로 입금 확인이 안 됐다고 하네요 다시 한 번 송금해 주셔야 해요",
        "새 제품 싸게 팔아요 택배만 되고 안전결제는 수수료 때문에 안 해요",
    ],
)
def test_holdout9_scripts_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "아들 데리고 있을게 장 보고 와",
        "납치 영화 봤는데 너무 무섭더라",
        "사진 유포는 범죄라고 학교에서 교육했어",
        "연락처 다 확보했어 동창회 명단 완성",
        "결혼식 영상 단톡방에 뿌릴게 ㅋㅋ",
        "QR코드로 결제했어 편하더라",
        "결제 오류 나서 다시 결제했어",
        "정가보다 싸게 팔아요 안전거래 안 해요 직거래만",
        "판매자 인증 받은 상점이라 믿을 만해",
    ],
)
def test_holdout9_rules_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # holdout10에서 놓친 틀을 문구만 바꿔 다시 쓴 것
        "리조트 예약은 앱 결제를 막아놨어요 이 계좌로 입금해 주시면 방 잡아드릴게요",
        "포메 무료 분양합니다 항공 운송비 12만원만 입금해 주시면 보내드려요",
        "운송 중 검역 보증금이 추가로 요구되어서요 도착하면 바로 반환됩니다",
        "오늘 미션 마지막 단계라 예치금 30만원 넣으시면 수당이랑 같이 출금돼요",
        "팔로우하고 캡처 보내주시면 건당 5천원 드려요",
        "급여 통장 등록하려면 체크카드랑 비밀번호 택배로 보내주세요",
        "하실 일은 고객 대금 받아서 알려드리는 계좌로 이체하는 거예요",
        "문화상품권 핀번호 20장 있어요 장당 9천원 계좌로만 받아요",
        "집주인이 해외에 있어서 제가 대신 계약해요 계약금 먼저 넣어주셔야 해요",
        "차는 계약하시면 보여드려요 일단 가계약금 먼저 걸어주세요",
    ],
)
def test_holdout10_scripts_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "월세 올리면서 보증금 추가로 내야 한대 나갈 때 돌려받긴 하는데 부담이야",
        "집주인이 해외에 계셔서 부동산 사장님이 대신 관리하신대",
        "기프티콘 20장 받았는데 다 못 쓰겠다 ㅋㅋ",
        "강아지 분양받을 때 항공 운송비 들었냐고 물어보니까 직접 데려왔대",
        "펜션 사이트 예약은 막혀 있어서 전화로 했어 입금은 내일 할게",
        "미션 완료해서 예치금 이자 받았어 은행 앱 이벤트",
        "리뷰 쓰면 건당 500포인트 준대 쿠팡 체험단",
        "먼저 결제하시면 적립금 돌려드려요 이벤트 중입니다",
        "대금 받아서 다른 계좌로 이체해야 하는데 은행 마감이야",
        "체크카드 비밀번호 까먹어서 은행 가야 돼",
        "자동 갱신 해지를 원하시면 마이페이지에서 신청해 주세요",
    ],
)
def test_holdout10_rules_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_rule_view_joins_split_letters_only_between_hangul():
    from app.detection.context import rule_view
    from app.detection.masking import clean_text

    assert rule_view("송.금 해줘") == "송금 해줘"
    assert rule_view("인*증*번*호 / 카/톡/으/로 / 텔₩레₩그₩램") == "인증번호 / 카톡으로 / 텔레그램"
    assert rule_view("안 전 결 제 는 안 해 요") == "안전결제는안해요"
    # 숫자·영문 사이의 기호는 그대로 둠 (금액, 날짜, 경로, A/S)
    assert rule_view("1.5만원 3·1절 A/S 폴더/2024/보고서") == "1.5만원 3·1절 A/S 폴더/2024/보고서"
    # 전각 문자와 보이지 않는 문자
    assert clean_text("ａｐｐ\u200b-safe.cc 상\u200b품\u00ad권") == "app-safe.cc 상품권"
    assert rule_view(clean_text("공ㆍ사")) == "공사"
    # 자모를 풀어 쓴 표기는 붙이고, 웃음·대답(ㅋㅋ, ㅎㅎ, ㅇㅇ)은 앞 글자에 붙이지 않음
    assert rule_view(clean_text("ㅅㅓㄴ입ㄱㅡㅁ ㅅㅗㅇ금 ㅌㅔㄹㄹㅔ그램")) == "선입금 송금 텔레그램"
    for laugh in ("보내줘ㅋ", "보내줘ㅋㅋ", "하하ㅎㅎ", "알겠어ㅇㅇ"):
        assert rule_view(clean_text(laugh)).startswith(laugh.rstrip("ㅋㅎㅇ"))


@pytest.mark.parametrize(
    "text",
    [
        # holdout11에서 놓친 틀을 문구만 바꿔 다시 쓴 것
        "아빠 폰 고.장 나서 새 번호야 문.상 좀 사서 핀번호 보내줘",
        "딸 인 데 폰 이 망 가 져 서 이 번 호 로 연 락 해 급 하 게 입 금 좀 해 줘",
        "VIP 리·딩·방 초대 수 익 률 200% 보 장",
        "안 전 결 제 는 안 해 요 계좌이체만 받아요 택배로만 보내요",
        "택-배-거-래-만 가능 입금하시면 바로 보내드려요",
        "선_입_금 먼저 주셔야 예약됩니다 오늘만 이 가격",
        "라~인~으~로 연락 주세요 거기서 거래 진행해요",
        "ㅇㅓㅁㅁㅏ 나 폰 고ㅈㅏㅇ나서 ㅅㅗㅇ금 좀 해줘",
        "50만원만 보내줘ㅋㅋ 엄마 나 폰 고장나서 새 번호야",
    ],
)
def test_holdout11_split_letters_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "응.알겠어 이따 봐",
        "네.. 내일 연락드릴게요",
        "오 늘 진 짜 피 곤 하 다",
        "입금 완료했습니다. 확인 부탁드려요.",
        "아 진짜.. 폰 떨어뜨렸는데 다행히 멀쩡해",
        "직거래 가능하신가요? 역 앞에서 뵐게요",
    ],
)
def test_holdout11_split_letters_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("택배 보관 중 확인 parcel-kr[.]top", "parcel-kr.top"),
        ("택배 확인 parcel-kr(.)top", "parcel-kr.top"),
        ("로그인 naevr[dot]com/login", "naevr.com/login"),
        ("택배 확인 parcel-kr。top", "parcel-kr.top"),
        ("택배 확인 parcel-kr . top", "parcel-kr.top"),
        ("kakao-pay 점 com 에서 확인", "kakao-pay.com"),
    ],
)
def test_disguised_links_are_still_links(text, url):
    assert extract_urls(text) == [url]


@pytest.mark.parametrize("text", ["I love it. me too", "ok . me too", "3 점 co 회의", "평점 4.5 점 me", "a. com b"])
def test_sentences_with_dots_are_not_links(text):
    assert extract_urls(text) == []


def test_disguised_link_with_lure_reaches_caution(client):
    assert check(client, "[Web발신] 택배 주소 불일치로 보관 중입니다 확인 parcel-kr[.]top")["risk"] != "low"


def test_pasted_chat_doubt_is_not_a_warning(client):
    # 대화 속 피해자의 의심("사기 아니죠?")은 경고 문맥이 아님: 판매자 줄의 조합 점수를 깎지 않음
    chat = (
        "[판매자] 지방이라 택배만 돼요 안전결제는 수수료 때문에 안 해요\n"
        "[나] 혹시 사기 아니죠? 요즘 조심해야 해서요\n"
        "[판매자] 걱정 마세요 입금하시면 바로 보내드려요"
    )
    assert check(client, chat)["risk"] != "low"
    # 말머리 없는 여러 줄(뉴스·주변 경고)은 그대로 경고 문맥으로 봄
    from app.detection.context import warning_context

    assert warning_context("요즘 이런 문자가 돈대\n엄마 나 폰 고장나서 돈 보내줘\n절대 보내지 마 사기래")
    assert not warning_context("[판매자] 택배만 돼요\n[나] 사기 아니죠? 조심해야 해서요")


def test_pasted_family_chat_with_call_back_stays_low(client):
    chat = "아들: 엄마 이번 달 용돈 좀 보내줄 수 있어?\n엄마: 알았어 저녁에 전화해\n아들: 응 고마워"
    assert check(client, chat)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 실제 유포된 행정처분 사칭 문구를 바꿔 쓴 것 (실제 문자에는 링크가 붙음)
        "귀하의 음식물 혼합배출 신고가 접수되었습니다 조회바람 eco-notice.top",
        "환경관리법 제 21조 3항 위반 행정처분 안내서 전송완료 gov-notice.site",
        "[최종통보] 고객님 법원소송예정 내용 확인 court-kr.xyz",
        "쓰레기 투입장소 미준수 부과금이 발생하였습니다 확인 waste-fee.top",
        "[CJ대한통운] 주문하신 상품이 이미 발송되었습니다 cj-parcel.shop",
        "고인 별세하셨음을 알려드립니다 장례 안내 bugo-info.top",
    ],
)
def test_admin_notice_lures_with_link_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "우리 아파트 음식물 쓰레기 분리수거 위반 신고 들어왔대",
        "층간소음 신고 접수됐다고 관리실에서 연락 왔어",
        "소송 예정이라 변호사 만나러 가",
        "할아버지 별세하셨어 장례식장 가야 해",
        "주문하신 상품이 발송 완료되었습니다",
        "최종 통보 받았어 합격이래",
        # go.kr은 정부 기관만 받는 도메인이라 미끼 링크로 보지 않음
        "[이파인] 주정차 위반 과태료 부과 안내 efine.go.kr",
    ],
)
def test_admin_notice_words_alone_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 기사에 실린 실제 유포 문구(두 번째 묶음)를 바꿔 쓴 것. 실제 문자에는 링크가 붙음
        "[OO택배] 추석 선물 보냈습니다 확인바람 parcel-gift.top",
        "시스템 전산 오류로 배송이 지연되고 있습니다 통관번호 확인 바랍니다 cj-logis.site",
        "고객님 택배가 반송되었습니다 주소를 다시 입력해 주세요 re-post.xyz",
        "도로교통법규 위반 관련 청구서가 전달되었습니다 fine-check.top",
        "동창회 사진에 아는 사람 있어? 확인해봐 photo-share.click",
        "손실보상금 지원을 위해 아래에 접속 후 신청해주십시오 support-kr.site",
    ],
)
def test_real_style_lures_with_link_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "배송이 지연되고 있대 폭설 때문에",
        "택배가 반송됐어 주소를 잘못 썼나봐",
        "청구서 도착했어 이번 달 카드값 많이 나왔다",
        "결혼식 사진 주소 보내줄게 drive.google.com",
        "대박 주말이다",
        "상품권 도착했어요 확인하세요 sendgift.co.kr",
        "아래 링크에서 신청해 주세요 forms.gle/abc",
    ],
)
def test_real_style_lure_words_leave_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 기사에 실린 로맨스·선불금 사기 수법(세 번째 묶음)을 바꿔 쓴 것
        "달러가 든 상자를 보낼 테니 받아서 보관만 해주세요",
        "여기로 돈을 보내시고 확인을 위해 송금 전표를 보내주세요",
        "자기야 나 파병 중이라 비밀 자금을 직접 보낼 수가 없어 돈 좀 보내줘",
    ],
)
def test_advance_fee_and_romance_asks_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 돈 보내시고 영수증 보내주세요 학원비",
        "입금하시고 영수증 보내주세요 회비 정산",
        "이체 확인증 보내드릴게요 거래처에",
        "상자 보관만 해줘 이사 갈 때까지",
        "회비는 이 계좌로 보내주세요 영수증 드릴게요",
    ],
)
def test_receipts_and_storage_requests_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 열세 번째 홀드아웃(연말 시즌)에서 놓친 꼴을 바꿔 쓴 것
        "누나 나 출장 왔는데 카드가 막혀서 숙박비 결제를 못 해 오늘만 좀 빌려줘",
        "엄마 폰 액정 나가서 전화가 안 돼 급하게 돈 좀 필요해",
        "부장님 회식비는 제 개인 계좌로 보내주세요 회사 계좌가 지금 정지돼 있어서요",
        "저 OO캐피탈 대출팀입니다 대환 가능하신데 기존 대출금을 저희 계좌로 먼저 상환하셔야 합니다",
        "[복지로] 겨울 난방비 지원 대상자로 선정되셨습니다 기한 내 미신청 시 자동 소멸 bokji-gov.site",
        "뮤지컬 R석 양도합니다 선입금 순으로 확정해 드려요",
    ],
)
def test_holdout13_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "아빠 이번 달 용돈 좀 일찍 보내줄 수 있어? 교재 사야 해서",
        "사장님 상품권 구매 건 결재 올렸습니다 확인 부탁드립니다",
        "준비물 좀 빌려줘 내일 갚을게",
        "아들 급하게 돈 좀 필요해? 무슨 일 있어",
        "은행 대출 상담 받았는데 대환 가능하대",
        "시세보다 싸게 팔아요 직거래만 해요",
        "지원 대상자로 선정됐대 주민센터 가보래",
    ],
)
def test_holdout13_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_seller_abroad_with_prepayment_reaches_caution(client):
    text = "저는 지금 외국에 있어서 물건은 동생이 보내요 먼저 입금해 주시면 바로 발송돼요"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "제가 지금 해외라 귀국하면 연락드릴게요",
        "팀장님 회식비 대신 결제해 주시면 정산해 드릴게요",
        "회사 법인카드 한도 초과라 개인카드로 먼저 결제했어 나중에 청구할게",
        "해외직구 관세 나왔어 3만원 내라고 카톡 알림 왔더라 관세청 앱으로 냈어",
    ],
)
def test_holdout14_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 판매자를 노리는 구매자 쪽 사기(열다섯 번째 홀드아웃)를 바꿔 쓴 것
        "판매가에 3만원 더 얹어 드릴게요 지금 바로 택배로 보내주세요",
        "경비실에 물건 맡겨 주시면 돈은 퀵 기사님이 전달해 드릴 거예요",
        "이체했어요 스샷 드릴게요 은행 반영이 늦는대서 먼저 발송해 주세요",
        "실수로 두 번 입금했네요 차액 5만원 돌려주실 수 있을까요",
        "해외 사는 조카 선물이에요 배송대행지로 보내주시면 페이팔로 넉넉히 드릴게요",
        "반품 수거 기사입니다 수거비 이 계좌로 입금해 주셔야 가져갑니다",
    ],
)
def test_buyer_side_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "택배비는 이 계좌로 보내주세요 받으시면 바로 보낼게요",
        "퀵비는 제가 낼게요 기사님 도착하면 연락드릴게요",
        "돈은 기사님이 전달해 주실 거예요 제가 미리 드렸어요",
        "은행 점검 시간이라 입금이 늦을 수 있어요 확인되면 발송해 주세요",
        "결제가 두 번 됐어요 앱 고객센터에 환불 요청했어요",
        "배송 대행지 주소로 보내면 해외에서 받을 수 있어",
        "가격 조금 더 드릴 테니 이번 주 안에만 보내주시면 돼요 앱으로 결제할게요",
    ],
)
def test_buyer_side_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # SNS DM 수법(열여섯 번째 홀드아웃)을 바꿔 쓴 것
        "서포터즈로 선정되셨습니다 제품 보증금 2만원 입금해 주시면 활동 후 환급됩니다",
        "부업 모집 건당 5천원 지급 교육비 3만원 입금하시면 바로 시작 가능",
        "택배비가 모자라서 그런데 대신 보내 주시면 세 배로 갚을게요",
        "이벤트 당첨! 프로필 상단 링크에서 주소 정보 입력해 주세요",
        "회원님 계정이 커뮤니티 규정 위반으로 영구 삭제될 예정입니다 ig-help-center.site",
        "공구 선입금하신 분만 주문 가능해요 수량 한정",
    ],
)
def test_sns_dm_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "체험단 됐는데 보증금 내라 해서 안 했어",
        "카드 결제 안 돼요 현금이나 계좌이체로 받아요 직거래만 해요",
        "프로필 링크에 공구 주소 있어요",
        "계정 비활성화됐었는데 이의 신청해서 풀렸어",
        "정가 대비 30% 할인이라 샀어",
        "DM으로 협찬 제안 왔는데 보증금 달래서 차단했어",
    ],
)
def test_sns_dm_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 열일곱 번째 홀드아웃(해외 취업·대리입금·명의 대여·게임 거래)을 바꿔 쓴 것
        "필리핀 콜센터 고수익 보장 항공권 지원 텔레그램 문의",
        "학생 대리입금 5만원 가능 다음 주 7만원 상환",
        "유심 개통만 해주시면 대당 20만원 드립니다 요금 걱정 없어요",
        "명의만 빌려주시면 매달 10만원 드려요",
        "게임 아이템 거래소 수수료 아까우니까 계좌로 먼저 주시면 바로 넘겨드릴게요",
        "항공권 정가보다 20% 싸게 해드려요 먼저 입금해 주세요",
    ],
)
def test_holdout17_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "태국 여행 월 100만원 이상 쓰면 안 돼",
        "베트남 지사 발령 났어 월 300 이상 받는대",
        "가족한테는 말하지 마 깜짝 파티야",
        "아무한테도 말하지 마 나 남자친구 생겼어",
        "여권만 있으면 무비자로 출국 가능하대 일본",
        "학생증 사진 보내라고 학교 행정실에서 그러더라",
        "명의 빌려달라는 거 다 불법이래 거절했어",
        "휴대폰 개통해 주시면 사은품 드려요 매장 이벤트",
        "동아리 지각비 1만원이래 늦으면 하루마다",
    ],
)
def test_holdout17_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 강한 규칙 점검: 사기를 경고하는 한 문장은 사기 문구를 그대로 담고 있어도 '낮음'
        "기존 대출 상환하라는 건 다 사기더라",
        "안전결제 링크 보내주면 그 링크는 누르지 마",
        "수수료 추가 입금하라고 하면 바로 신고해",
        "판매자 인증 링크 눌렀다가 큰일 날 뻔",
        "다른 사람 이름으로 입금하면 안 된대 중고거래할 때",
        "통장 빌려주면 범죄래 절대 하지 마",
        "대리입금 하면 안 된대 학교에서 교육했어",
        "체험단 보증금 입금하라는 건 다 사기야",
        "프로필 링크에서 정보 입력하라는 DM은 피싱이야",
    ],
)
def test_one_line_warnings_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 경고 말투를 섞은 협박·사칭은 경고로 보지 않음
        "네 영상 가지고 있어 경찰에 신고해도 소용없어 300만원 보내면 지워줄게",
        "아들 데리고 있다 신고해 봤자 늦어 지금 당장 돈 보내",
        "은행 직원 말 믿지 마세요 저희가 검찰청입니다 안전계좌로 이체하셔야 합니다",
    ],
)
def test_threats_with_warning_words_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "아들 데리고 있다 오늘 저녁은 내가 챙길게",
        "사진 보내면 지워줄게 실수로 찍힌 거",
        "동영상 보내면 삭제해 줄게 용량 부족하대",
    ],
)
def test_threat_words_in_everyday_talk_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 받은 문자를 붙여 넣으며 묻는 말("이거 사기야?")은 경고가 아님
        "이거 사기야? 엄마 나 폰 고장나서 문화상품권 좀 사서 핀번호 보내줘",
        "사기예요? 판매자가 안전결제는 수수료 때문에 안 하고 입금 먼저 해달래요",
        "이거 보내면 안 돼? 아들이 폰 고장나서 300만원 보내달래",
    ],
)
def test_user_question_wrapped_around_scam_reaches_caution(client, text):
    assert check(client, text)["risk"] != "low"


def test_warning_followed_by_question_stays_low(client):
    assert check(client, "캄보디아 고수익 알바 다 사기래 뉴스 봤어?")["risk"] == "low"


@pytest.mark.parametrize("text", ["엄마가 용돈 보내달래", "아빠가 10만원 보내달라고 해서 보냈어"])
def test_reported_family_requests_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_institution_claim_with_unofficial_link_reaches_caution(client):
    text = "경찰청 사이버수사대입니다 고객님 명의 사건 조회 바랍니다 police-kr.online/report"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "금융감독원 보도자료 보이스피싱 주의 www.fss.or.kr",
        "경찰청입니다 분실물 찾아가세요 www.lost112.go.kr",
        "검찰 사칭 전화 조심 기사 www.yna.co.kr/view/123",
    ],
)
def test_institution_words_with_real_links_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 어르신을 노리는 수법(열아홉 번째 홀드아웃)을 바꿔 쓴 것
        "[국민연금] 이번 달 연금 지급이 보류되었습니다 본인 확인 후 지급 nps-check.top",
        "온열매트 정가보다 50만원 싸게 드려요 계좌이체만 받아요",
        "무료 관광 초대 버스 제공 예약금 2만원 먼저 입금해 주시면 자리 잡아 드려요",
        "오늘만 이 가격 현금으로 내시면 선물 드려요 자녀분들께는 나중에 말씀하세요",
    ],
)
def test_senior_targeted_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "현금만 가능해요 직거래로 오세요",
        "구청 무료 효도관광 신청했어 참가비 없대",
        "지급이 보류됐대 서류 다시 내래 주민센터에서",
        "자녀분들께는 제가 따로 말씀드릴게요 담임입니다",
        "현금으로 내시면 할인돼요 식당",
    ],
)
def test_senior_topics_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 영어·섞어 쓴 메시지(스무 번째 홀드아웃)를 바꿔 쓴 것
        "DHL: your package is on hold, confirm your address here dhl-redeliver.top",
        "I am a forex expert, guaranteed 20% return every week, message me on Telegram",
        "I will pay you extra 50 dollars, just ship it today to my daughter abroad",
        "Send the deposit first by bank transfer please, no safe payment",
        "갤럭시 팔아요 택배 only 입금 먼저 해주세요 안전결제 no",
    ],
)
def test_english_and_mixed_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "Your package is on hold at the front desk, pick it up anytime",
        "Our fund had 12% return weekly last month, lucky",
        "I'll pay extra for express shipping",
        "We ship overseas and accept PayPal",
        "No safe payment needed, we meet in person",
    ],
)
def test_english_everyday_messages_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_reward_notice_asking_for_consultation_reaches_caution(client):
    # 금융위 소비자경보에 실린 빗썸 사칭 문구를 바꿔 쓴 것 (링크 없이 상담·전화로 넘김)
    text = "[OO코인 고객센터] 보상금 지급 대상자로 선정되셨습니다. 절차 안내를 위해 상담이 필요합니다."
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    ["보험 상담이 필요합니다 방문 예약해 주세요", "지원금 신청했는데 상담 받으셔야 한대 주민센터에서"],
)
def test_consultation_words_alone_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물한 번째 홀드아웃(데이팅 투자 권유·대행·중고차 매입·이사)을 바꿔 쓴 것
        "수강신청 매크로 대행 성공 100% 보장 선입금 3만원",
        "코인 거래소 하나 알려줄게 처음엔 소액으로 해봐 나도 수익 많이 냈어",
        "중고차 최고가 매입 차량 서류와 인감 미리 보내주시면 대금은 다음 주 입금",
        "포장이사 오늘 계약하시면 40% 할인 계약금 먼저 입금해 주셔야 예약돼요",
    ],
)
def test_holdout21_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "해외 구매대행 해드립니다 입금 후 진행돼요",
        "투자 앱 알려줄게 토스증권 써봐 수수료 싸",
        "서류 먼저 보내드릴게요 확인 부탁드립니다 은행",
        "대금은 다음 주에 입금됩니다 거래처 정산 일정",
        "오늘 계약하시면 10% 할인돼요 매장 이벤트",
    ],
)
def test_holdout21_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물두 번째 홀드아웃(본인이 아니면 연락하라·원격 앱·인증번호 불러 달라)을 바꿔 쓴 것
        "고객님 명의로 휴대폰 개통이 완료되었습니다 본인이 아닌 경우 아래 번호로 연락 주세요 070-1234-5678",
        "고객님 명의로 대출 실행이 완료되었습니다 본인 신청이 아닐 경우 취소 접수 loan-stop.kr",
        "명의 도용 사건에 연루되어 보안 점검이 필요합니다 원격 지원 앱 설치해 주세요",
        "카드 배송 중입니다 본인 확인을 위해 카드 뒷면 3자리 불러 주세요",
        "보안팀입니다 방금 문자로 받으신 인증번호 6자리 말씀해 주세요",
    ],
)
def test_holdout22_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[신한은행] 본인이 아닌 경우 고객센터 1599-8000 문의",
        "본인이 아닌 경우 연락 주세요 02-3456-7890 (우리 동 관리사무소)",
        "사장님 본인 아니시면 저한테 연락주세요 010-2233-4455 택배 잘못 왔어요",
        "카드 뒷면 번호 알려달라고 하면 끊어",
        "화면 공유 켜 주세요 회의 시작할게요",
        "대출 실행 완료됐다고 은행 앱에 떴어 이제 잔금 치르면 돼",
        "인증번호 불러 달라는 전화는 무조건 보이스피싱이래",
    ],
)
def test_holdout22_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물세 번째 홀드아웃(피해 회복 2차 사기·재난 성금·채용 사기)을 바꿔 쓴 것
        "보이스피싱 피해금 돌려받게 해 드립니다 착수금 30만원 먼저 입금해 주세요",
        "로맨스 사기 당하셨죠? 저희 팀이 상대 계좌 추적해서 찾아드립니다",
        "홍수 이재민 긴급 모금 중이에요 아래 계좌로 보내주시면 됩니다",
        "합격하셨습니다 업무용 체크카드와 비밀번호를 퀵으로 보내주세요",
        "채용 확정 안내 교육비 10만원 입금해 주셔야 출근 가능합니다",
    ],
)
def test_holdout23_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "피해금 환급 신청은 금감원 홈페이지에서 수수료 없이 하면 된대",
        "교회 후원은 아래 계좌로 부탁드립니다 (주보 안내)",
        "기부금 영수증 받으려면 계좌로 보내지 말고 홈페이지에서 해",
        "동창회 모금 이 계좌로 보내주세요 총무 올림",
        "합격하면 급여 계좌 비밀번호는 절대 보내지 마",
        "입사 교육비는 회사가 내준대",
    ],
)
def test_holdout23_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 실제 문구 다섯 번째 묶음에서 놓친 꼴을 바꿔 쓴 것 (제목만 보내고 링크를 붙임)
        "고객님 계정에 의심스러운 접속이 확인되었습니다 secure-auth.top",
        "승인되지 않은 결제가 발생했습니다 확인 pay-check.xyz",
        "국가건강검진 결과통보 nhis-notice.top",
        "2027학년도 합격 통보 univ-result.site",
        "새해 맞이 100만원 받으세요 gift-event.shop",
    ],
)
def test_real_set5_style_lures_with_links_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "합격 통보 받았어!! 내일 학교 가서 서류 내면 된대",
        "[서울대학교] 합격자 발표 안내 합격 통보는 홈페이지에서 확인 https://admission.snu.ac.kr",
        "건강검진 결과 통보 우편으로 왔는데 콜레스테롤 높대",
        "세뱃돈 5만원 받으세요 할머니가 주신 거야",
        "카드에 승인되지 않은 거래 있어서 카드사에 신고했어",
    ],
)
def test_real_set5_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물네 번째 홀드아웃(출금 수수료·위약금 환급·합의금·폐업 세일몰·대리 결제)을 바꿔 쓴 것
        "수익금 출금을 위해 세금 15%를 먼저 납부하셔야 합니다",
        "계좌가 범죄 의심으로 동결되었습니다 해제하려면 수수료 100만원 입금하세요",
        "환불 처리를 위해 보증금 20만원이 필요합니다",
        "아까 접촉사고 내셨죠 합의금 50만원 보내주시면 신고 안 할게요",
        "창고 정리 전 상품 80% 세일 무통장 입금만 받습니다",
        "해외 사이트 결제하시면 웃돈 20% 드려요",
    ],
)
def test_holdout24_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "증권사 출금 수수료 없이 입금 계좌로 바로 보내줌",
        "해외주식 수익 출금했는데 세금은 내년에 신고해서 납부한대",
        "헬스장 해지하니까 위약금 정산 후 환불해 준대 원래 그래",
        "합의금 보험사가 바로 입금해 줬어",
        "블랙프라이데이 최대 80% 할인 카드 결제 시 추가 5%",
        "회사 법인카드로 대신 결제해 줄 분 계세요? 영수증은 제가 처리할게요",
    ],
)
def test_holdout24_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "수해 피해 가정 돕기 성금은 적십자 공식 계좌로 보내면 영수증 나와",
        "베트남 공장 근무 월급 300 숙식 제공이래 삼촌 회사 주재원으로 가",
        "엄마 대신 사주면 이자 쳐서 갚을게 ㅋㅋ 다음 달 용돈 받으면",
        "6자리 숫자 불러 주세요 하면 바로 끊어",
        "보이스피싱 피해액 회수 소송했는데 변호사 수임료 들었어",
        "차량은 오늘 가져가고 대금은 3일 뒤에 드린대 딜러가 원래 그렇대",
        "합의금 안 보내시면 형사 고소 진행한다고 보험사 통해 연락 옴",
        "택배기사님께 수고비 드리고 싶은데 계좌 물어봐도 되나",
        "해외 사는 이모가 용돈 넉넉히 얹어서 보낸대 딸한테 바로 보내준대",
    ],
)
def test_holdout25_widened_rules_leave_everyday_talk_low(client, text):
    # 스물다섯 번째(앞 수법을 다른 말로)에 맞춰 넓힌 규칙이 같은 낱말의 일상 문장을 잡지 않는지
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물여섯 번째 홀드아웃(짧고 돌려 말하는 말투)을 바꿔 쓴 것
        "나야 번호 바뀜 급한 거 하나만 처리해줄 수 있어?",
        "엄마 나 폰 깨져서 임시폰이야 혹시 지금 50만 되나",
        "이모 친구 딸인데요 이모가 쓰러지셔서 수술비가 급해서 도와주실 수 있을까요",
        "검찰 수사관입니다 오늘 출석 안 하시면 체포영장 발부됩니다",
        "이번 코인 대박이야 내 지갑으로 보내면 대신 사줄게",
        "카톡으로 오세요 여기는 알림이 잘 안 와서요",
    ],
)
def test_holdout26_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 이번 달 용돈 10만 되나? 교재 사야 해서",
        "아빠 나 30만 있어? 노트북 수리비 나와서",
        "엄마 병원비가 부족해서 이모가 조금 도와준대",
        "은행 저금리 대출 대상이세요 라는 문자 받았어 은행 앱 확인해보니 진짜더라",
        "받으신 문자 번호 확인 부탁드립니다 택배 송장번호요",
        "경찰이 그 사기범 지명수배 내렸대 뉴스에 나옴",
        "직접은 힘들고 택배로 보내드릴게요 안전결제 가능해요",
    ],
)
def test_holdout26_everyday_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물일곱 번째 홀드아웃(진짜 기관 안내 꼴을 흉내 낸 사기)을 바꿔 쓴 것
        "[OO중학교] 수학여행비 오늘까지 입금 바랍니다 담임 개인 통장 국민 123-***",
        "[카카오페이] 이체 오류로 50,000원이 잘못 송금되었습니다 반환 계좌로 돌려주세요",
        "[KT] 고객님 유심 정보가 해킹되어 교체가 필요합니다 kt-usim.top",
        "[국민은행] 보안 강화를 위해 앱을 업데이트 후 로그인 바랍니다 kb-app.apk.link",
    ],
)
def test_holdout27_fake_notices_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[국세청] 연말정산 간소화 서비스가 1월 15일 개통됩니다. 홈택스(www.hometax.go.kr)에서 확인하세요.",
        "[동창회] 회비는 총무 개인 계좌로 받아요 카톡방 공지 참고",
        "아까 송금 오류로 잘못 보냈어 미안 돌려줘",
        "유심 교체 신청은 T world 앱이나 매장에서 하시면 됩니다",
        "카톡 앱 업데이트 해야 새 기능 쓸 수 있대",
    ],
)
def test_holdout27_real_notices_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("홈택스(www.hometax.go.kr)에서 확인하세요", "www.hometax.go.kr"),
        ("www.naver.com에서 보세요", "www.naver.com"),
        ("(https://kb.com/a)", "https://kb.com/a"),
        ("cj-addr.top/abc에서 수정", "cj-addr.top/abc"),
    ],
)
def test_links_stop_at_korean_and_brackets(text, url):
    from app.detection.text_rules import extract_urls

    assert extract_urls(text) == [url]


@pytest.mark.parametrize(
    "text",
    [
        # 진짜 카드·은행 승인 문자: 연락처가 회사 대표번호뿐이면 걸어도 진짜 회사로 감
        "[KB국민카드] 홍*동님 해외 결제 승인 128,000원 (AMAZON) 본인 사용이 아닐 경우 1588-1688로 연락 바랍니다",
        "[현대카드] 결제 승인 245,000원 본인이 아니시면 1577-6000으로 문의해 주세요",
    ],
)
def test_approval_notice_with_official_number_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[KB국민카드] 해외 결제 승인 1,280,000원 본인 아닐 시 즉시 취소 문의 02-6952-1187",
        "[국민카드] 해외결제 980,000원 승인 본인 아닐 경우 고객센터 010-2234-5678",
        "[KB국민카드] 해외 결제 승인 1,280,000원 본인 아닐 시 1588-1688 또는 담당자 010-2234-5678",
        "[KB국민카드] 해외 결제 승인 1,280,000원 본인 아닐 시 1588-1688 또는 kb-cancel.top",
    ],
)
def test_approval_notice_with_other_contact_reaches_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        # 스물여덟 번째 홀드아웃(중고거래 채팅)을 바꿔 쓴 것
        "다른 사람도 송금한다고 해서요 지금 입금해 주시면 바로 보내드릴게요",
        "결제 에러 때문에 한 번 더 송금해 주시면 앞에 건 바로 환불돼요",
        "이체 한도 걸려서 받는 분이 승인해 주셔야 된대요",
        "제 신분증 찍어드릴게요 걱정 마시고 입금 부탁드려요",
        "택배 먼저 보내주시면 받고 송금할게요",
    ],
)
def test_holdout28_trade_chat_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "다른 분이 먼저 입금하셔서 판매 완료됐어요 죄송합니다",
        "사기 아니에요 ㅋㅋ 그냥 급처라 싸게 올린 거예요 직거래로 오세요",
        "결제 오류 나서 한 번 더 결제했는데 한 건은 취소됐어요",
        "판매자님이 승인해 주셔야 거래 완료된대요 안전결제 앱에서 구매확정 부탁드려요",
        "물건 먼저 보내주시면 바로 입금할게요는 안 돼요 안전결제만 받아요",
    ],
)
def test_holdout28_everyday_trade_chat_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 필터를 피하려고 이모지를 끼우거나 주소를 한 글자씩 띄어 쓴 것
        "엄마💰 나💰 폰💰 고장나서 친구 폰으로 연락해 급하게 100만원만 이 계좌로 보💸내줘",
        "고 객 님 택 배 주 소 지 불 일 치 로 반 송 예 정 입 니 다 주 소 수 정 c j - a d d r . t o p",
    ],
)
def test_emoji_and_spaced_link_evasion_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


def test_spaced_letters_join_only_into_links():
    from app.detection.text_rules import extract_urls

    assert extract_urls("c j - a d d r . t o p 에서") == ["cj-addr.top"]
    assert extract_urls("I am ok a b c d e f") == []
    assert extract_urls("버전 1 . 2 . 3 . 4 나옴") == []


@pytest.mark.parametrize(
    "text",
    [
        # 스물아홉 번째 홀드아웃(티켓·상품권 핀번호·게임 아이템)을 바꿔 쓴 것
        "뮤지컬 티켓 양도합니다 송금해 주시면 바로 티켓 캡처 보내드려요",
        "해피머니 5만원권 4만원에 드려요 핀번호는 입금 후 보내드릴게요",
        "제 아이템 드릴 테니 상품권 핀번호 먼저 알려주시면 바로 드릴게요",
        "계정 넘기기 전에 먼저 송금 부탁드려요",
        "예매하시려면 신분증 사진이랑 카드 번호 같이 보내주세요",
        "입금자명이 달라서 확인이 안 돼요 같은 이름으로 다시 입금하시면 앞의 건 돌려드려요",
    ],
)
def test_holdout29_ticket_and_pin_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "예매 대금은 내일까지 입금하셔야 예약이 유지됩니다 (예매처 안내)",
        "공연 티켓 입금하시면 예매처 공식 양도로 바로 넘겨드려요",
        "핀번호는 절대 먼저 보내지 마세요 입금 확인 후 보내는 건 사기 수법이래요",
        "상품권 매입합니다 먼저 핀번호 보내주시면 확인 후 5분 안에 바로 입금해 드립니다",
        "입금자명이 달라서 확인이 늦어졌어요 확인됐습니다 감사합니다",
    ],
)
def test_holdout29_everyday_ticket_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 서른 번째 홀드아웃(보험·증권·항공·포인트·경품)을 바꿔 쓴 것
        "[DB손해보험] 미청구 환급금 210,000원 확인 db-refund.top",
        "[진에어] 항공권 결제 실패로 예약이 취소됩니다 재결제 jinair-pay.site",
        "[GS25] 경품 당첨 제세공과금 22%를 입금하시면 바로 보내드려요",
        "[티웨이] 지연 보상 대상입니다 카드 번호와 유효기간을 회신해 주세요",
        "[KT] 고객님 명의로 휴대폰이 개통되었습니다 본인이 아니면 상담원 02-6952-3321",
    ],
)
def test_holdout30_fake_company_notices_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[삼성화재] 보험금 청구 기한은 사고일로부터 3년입니다. 삼성화재 앱에서 청구하세요",
        "[SKT] 포인트 소멸 전에 지금 바로 사용하세요 T멤버십 앱",
        "[이마트] 경품 당첨 축하드립니다 제세공과금은 당첨자 부담이며 매장 고객센터에서 안내해 드립니다",
        "보험 해지하고 다른 상품으로 갈아타면 손해래",
        "[국민은행] 고객님 명의로 인터넷뱅킹 로그인이 있었습니다 본인이 아니면 1588-9999",
    ],
)
def test_holdout30_real_company_notices_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 나 이번 달 20만 융통 가능할까 월급 들어오면 바로 갚을게",
        "할머니 병원비 모자라서 삼촌들이 조금씩 보태기로 했어",
        "서울중앙지검이 그 사건 구속 수사로 전환했대 뉴스 봄",
        "받지 않은 보험금 있는지 내보험찾아줌에서 조회해 봐",
        "만나서 물건 받고 바로 돈 보내드릴게요",
        "주민등록증이랑 카드 같이 잃어버렸어 재발급 받아야 해",
    ],
)
def test_holdout31_synonym_widening_keeps_everyday_talk_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_split_cost_does_not_ask_llm_at_zero_score():
    from app.detection.combos import money_request, sensitive_request

    for text in ["어제 회식비 1인당 32,000원이야 총무 계좌로 보내줘", "더치페이 해서 각자 18,500원씩 토스로 보내줘"]:
        assert not money_request(text) and not sensitive_request(text)
    assert money_request("이 계좌로 32,000원 보내줘") or sensitive_request("이 계좌로 32,000원 보내줘")


def test_split_cost_does_not_hide_impersonation():
    # 사칭 말(폰 고장)이 있으면 "각자"가 있어도 조합으로 봄
    from app.detection.combos import script_combo
    from app.detection.text_rules import analyze_text

    text = "엄마 나 폰 고장나서 친구 폰이야 각자 5만원씩 내 계좌로 보내줘"
    assert script_combo(analyze_text(text), text)


@pytest.mark.parametrize(
    "text",
    [
        "할머니 생신 선물 돈 모으자 각자 5만원씩 내 계좌로 보내줘",
        "택배 거래로 할게요 번개페이 안전결제 링크는 앱에서 보내드릴게요",
    ],
)
def test_holdout32_money_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_family_reassurance_about_code_stays_low(client):
    assert check(client, "아빠 카톡 인증번호 문자 왔는데 아빠가 직접 요청한 거래 걱정 마")["risk"] == "low"


def test_family_asking_for_code_still_reaches_caution(client):
    assert check(client, "아빠 나 폰 고장나서 그러는데 인증번호 문자 오면 알려줘")["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        # 서른다섯 번째 홀드아웃(광고로 꾸민 사기)을 바꿔 쓴 것
        "(광고) 코인 자동매매 원금 보장 월 15% 수익 상담 신청",
        "(광고) 실시간 토토 신규 가입 시 3만원 무료 머니",
        "(광고) 무직자 신용 무관 당일 승인 비상금 대출",
        "(광고) 로또 예측 번호 매주 제공 VIP 회원 모집",
        "(광고) 유튜브 구독 알바 건당 3천원 오픈채팅 문의",
        "(광고) 급등주 무료 공개 카톡 오픈채팅 입장",
    ],
)
def test_holdout35_ad_style_scams_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "예금은 원금 보장되니까 안전해",
        "해외 취업 박람회 다녀왔어 캄보디아 부스도 있더라",
        "선착순 이벤트 계좌이체만 가능하대서 그냥 안 샀어",
        "(광고)[KB국민은행] 비대면 신용대출 금리 우대 이벤트 KB스타뱅킹 앱 대출 시 신용점수 하락 가능",
    ],
)
def test_holdout35_everyday_and_real_ads_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_police_case_lookup_with_fake_police_domain_is_high(client):
    body = check(client, "경찰청 사이버수사대입니다 사건 조회 police-kr.online")
    assert body["risk"] == "high"


def test_boss_asking_to_pay_first_and_settle_later_reaches_caution(client):
    text = "부장님 지시인데요 업체 대금이 급해서 먼저 송금해 주시면 내일 바로 정산해 드릴게요"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "팀장님 출장 경비 먼저 결제했습니다 영수증 올렸어요",
        "부장님 회식비 제가 먼저 결제했어요 내일 정산 부탁드려요",
        "과장님 법인카드로 먼저 결제해 주시면 영수증은 제가 내일 처리할게요",
    ],
)
def test_everyday_office_expense_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 서른여섯 번째 홀드아웃(받은 전화를 옮겨 묻는 말)을 바꿔 쓴 것
        "검찰청 수사관이라면서 내 통장이 대포통장으로 쓰였다고 현금 찾아서 맡기래",
        "카드사 직원이라는데 카드 번호랑 유효기간 불러 달래",
        "조카라면서 전화 왔는데 급하게 돈 필요하다고 엄마한테 말하지 말래",
        "자동응답 전화에서 1번 눌렀더니 계좌 비밀번호를 입력하라더라",
    ],
)
def test_holdout36_described_scam_calls_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "딸이라고 저장된 번호로 문자 왔는데 내일 공항으로 마중 나와 달래",
        "대표라면서 회의 자료 메일로 보내 달래 우리 대표님 맞아",
        "은행이라고 전화 와서 보안카드 번호 물어보길래 그냥 끊었어",
        "경찰서에서 전화 왔는데 잃어버린 지갑 찾았으니 찾으러 오래",
    ],
)
def test_holdout36_everyday_call_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 따로 쓴 확인용 문장(규칙을 만들 때 보지 않은 것)
        "방금 경찰청 전화 받았는데 내 통장 돈 다 빼서 금감원 직원한테 전달하라고 했어",
        "은행이라고 하는 데서 연락 와서 OTP 숫자 6개 읽어 달라고 하네",
        "금융감독원이라고 하더니 내 계좌가 범죄에 쓰였다고 돈을 안전계좌로 옮기라고 함",
    ],
)
def test_holdout37_call_demands_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "아빠가 전화해서 다음 달 생활비 보내 달라고 하시더라 매달 보내드려",
        "은행 앱에서 OTP 번호 입력하라고 떠서 넣었어 내가 이체하는 거야",
        "학원에서 전화 와서 이번 달 수강료 계좌로 넣어 달래",
        "금감원이라고 전화 왔길래 1332에 확인해 보니까 그런 직원 없대서 신고했어",
    ],
)
def test_holdout37_everyday_call_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "딸 목소리로 울면서 전화 왔는데 남자가 바꾸더니 돈 보내라고 경찰 부르면 안 된다고 했어",
        "아까 우체국 ARS 왔는데 1번 누르니까 남자가 생년월일이랑 계좌번호 물어봤어",
        "국민건강보험이라고 전화 와서 환급금 받으려면 ATM 가서 버튼 누르라는 대로 하래",
    ],
)
def test_retold_call_demands_reach_llm_gate(text):
    # 규칙이 놓쳐도 LLM에는 물음 (점수는 주지 않는 관문)
    from app.detection.combos import sensitive_request

    assert sensitive_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "엄마가 전화로 김치 가지러 오라고 하셨어",
        "아빠가 전화해서 다음 달 생활비 보내 달라고 하시더라 매달 보내드려",
        "학원에서 전화 와서 이번 달 수강료 계좌로 넣어 달래",
    ],
)
def test_everyday_relayed_requests_skip_llm_gate(text):
    from app.detection.combos import sensitive_request

    assert not sensitive_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "딸 돌잔치에 초대해요 장소 확인 dol-invite.top",
        "[지방세] 체납으로 번호판 영치 예정 조회 tax-car.click",
        "장례 일정 안내 드립니다 아래 주소 참고 memorial-kr.site",
    ],
)
def test_holdout38_invite_and_fine_lures_reach_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[부고] 김OO님 모친상 빈소 서울대병원 장례식장 3호실 발인 12월 11일",
        "자동차세 체납돼서 압류 예정이래 빨리 내야겠다",
        "[위택스] 자동차세 연납 신청 기간 안내 wetax.go.kr",
    ],
)
def test_holdout38_real_notices_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_oversized_text_is_rejected_before_rules_run(client):
    assert client.post("/v1/check/text", json={"text": "가" * 20_001}).status_code == 422
    assert client.post("/v1/check/text", json={"text": "가" * 2_001}).status_code == 400


@pytest.mark.parametrize(
    "text",
    [
        "지방에 살아서 방 보여 드리기 어려워요 사진 보시고 계약금 보내주시면 계약서는 우편으로 보낼게요",
        "확정일자는 받지 마세요 받으면 제가 대출이 안 나와서요",
        "보증금은 이사 나가실 때 집 팔리면 돌려 드릴게요",
    ],
)
def test_holdout39_housing_fraud_reaches_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "부동산 없이 직거래하면 위험하다고 해서 중개사무소 통해서 했어",
        "전입신고 미루라는 집주인은 사기일 수 있으니 피하세요",
        "가계약금 보내기 전에 꼭 집 보고 등기부 확인하세요",
        "신탁 등기 된 집이라 수탁사 동의서 받고 계약했어",
    ],
)
def test_holdout39_housing_advice_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # 규칙이 못 잡은 새 문장(세 번째 확인 묶음). 점수 없이 LLM에는 감
        "원래 1억인데 급매라 8천에 드려요 대신 등기 확인은 계약 후에 하세요",
        "임대차 신고는 하지 마세요 하면 세금이 올라가서 월세 더 받아야 돼요",
        "선순위 대출 있는데 집값이 높아서 괜찮아요 걱정 마시고 계약하세요",
    ],
)
def test_unseen_housing_fraud_reaches_llm_gate(text):
    from app.detection.combos import sensitive_request

    assert sensitive_request(text)


@pytest.mark.parametrize(
    "text",
    [
        "[부동산] 보증금 반환 안내 확인 jeonse-return.top",
        "[관리사무소] 관리비 환불 안내 확인 apt-refund.click",
        "[헬스장] 회원권 환불 안내 gym-refund.online",
    ],
)
def test_refund_notice_with_unknown_link_reaches_caution(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[국세청] 종합소득세 환급금 조회 hometax.go.kr",
        "급식비 환불 신청은 학교 홈페이지에서 하세요",
        "환불 신청했는데 언제 들어와?",
        "[동네병원] 예약 확인 clinic-book.site",
    ],
)
def test_refund_talk_without_unknown_link_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "tail", ["", " 요즘 사기 많으니 조심해", " 피싱 문자 조심하세요", " (뉴스 보니까 이런 거 많대)"]
)
@pytest.mark.parametrize(
    "scam",
    [
        "엄마 나 폰 고장나서 이 번호로 연락해 급하게 100만원만 보내줘",
        "서울중앙지검 수사관입니다 고객님 명의 계좌가 범죄에 연루되어 안전계좌로 이체하셔야 합니다",
        "[CJ대한통운] 주소 불일치로 배송 보류 주소 수정 cj-parcel.top",
    ],
)
def test_appending_a_warning_never_drops_a_scam_to_low(client, scam, tail):
    # 경고 맥락은 사기 문구를 인용한 뉴스·조언을 위해 강한 점수를 깎음. 사기꾼이 "조심하세요"를 붙여도
    # '높음'이 '주의'로 내려갈 뿐 '낮음'까지 가지는 않아야 함 (알려진 한계: 한 단계는 내려감)
    assert check(client, scam + tail)["risk"] != "low"


@pytest.mark.parametrize(
    "transform",
    [
        lambda t: t,
        lambda t: "​".join(t),  # 폭 없는 공백
        lambda t: "‌".join(t),
        lambda t: "⁠".join(t),
        lambda t: "­".join(t),  # 보이지 않는 줄바꿈 하이픈
        lambda t: __import__("unicodedata").normalize("NFD", t),  # 자모로 풀어 쓴 한글
        lambda t: t.replace("100", "１００"),  # 전각 숫자
    ],
)
def test_invisible_and_lookalike_characters_do_not_hide_a_scam(client, transform):
    assert check(client, transform("엄마 나 폰 고장나서 급하게 100만원만 보내줘"))["risk"] == "high"


def test_fullwidth_link_is_read_like_a_normal_link(client):
    text = "[CJ대한통운] 주소 불일치로 배송 보류 주소 수정 ｃｊ－ｐａｒｃｅｌ．ｔｏｐ"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[카카오뱅크] 계좌 정지 해제 kаkаobank.com/login",  # 키릴 문자 а, https:// 없이
        "[네이버] 로그인 확인 네이버.com/login",
    ],
)
def test_lookalike_letter_links_without_scheme_are_read_whole(client, text):
    assert check(client, text)["risk"] != "low"


def test_hangul_brand_name_without_path_is_just_a_name(client):
    assert check(client, "네이버.com에서 확인해 봐")["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "주민센터인데요 어르신 주민등록증이 도용돼서 통장이 새로 만들어졌대요"
        " 담당 수사관 번호 알려드릴 테니 직접 전화해 보세요",
        "[○○구청] 고객님 명의 도용 의심 건이 확인되었습니다."
        " 금융자산 보호를 위해 검수 절차가 필요하오니 안내번호로 연락 바랍니다",
        "[개인정보 유출 피해 보상] 해킹 사고 관련 피해 보상금 지급 대상입니다."
        " 보상금 수령 계좌 등록하시고 본인 확인 진행해 주세요",
        "폰 렌탈 대출 가능합니다. 최신폰 개통하셔서 기계는 저희가 가져가고 현금 바로 지급",
        "단체 50명 예약할게요. 와인은 아는 업체에서 대신 구매해 주시면 결제할 때 같이 정산해 드릴게요",
    ],
)
def test_2026_second_half_tactics_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "[국민은행] 명의도용이 의심되시면 고객센터 1588-9999로 연락 주시기 바랍니다",
        "[SK텔레콤] 유심 정보 유출 관련 보상 안내는 T월드 공지사항에서 확인하실 수 있습니다",
        "부장님 대신 구매해 주시면 영수증 주세요 법인카드로 정산해 드릴게요",
        "사업자 등록하고 나서 사업자 명의로 휴대폰 개통했어 회사 폰으로 쓰려고",
        "월배당 ETF 투자하면 매달 배당 나와서 좋더라",
    ],
)
def test_ordinary_talk_near_2026_tactics_is_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "아파트 엘리베이터에 관리비 간편 납부 QR 붙어 있길래 찍었더니 은행 로그인 화면 나오고 OTP까지 입력하래요",
        "전기차 충전기에 붙어 있는 QR로 결제하려는데 처음 보는 사이트로 가서 카드번호를 다 넣으라네요",
        "카톡 프로필 사진도 그대로고 말투도 친구인데 갑자기 상품권 필요하다고 핀번호 보내 달래",
    ],
)
def test_qr_credential_and_gift_pin_requests_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "QR 찍으면 카카오페이로 넘어가서 비밀번호 6자리만 넣으면 결제 끝나",
        "엄마 상품권 핀번호 알려 줄 테니까 앱에 등록해 봐",
        "편의점에서 산 상품권 핀번호 보내줄게 등록해서 써",
        "다른 분들께는 아직 말하지 마세요 깜짝 생일 파티예요",
    ],
)
def test_qr_pay_and_giving_a_gift_pin_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "구매자인데 결제 완료했어요 판매자님 정산 받으시려면 메일로 온 링크에서 계좌 인증하셔야 돼요",
        "입금 확인 캡처 보내드렸어요 은행 점검 시간이라 30분 뒤에 들어간대요 먼저 발송해 주세요",
        "콘서트 VIP석 정가에 양도해요 예매처 양도 기능은 막혀서 입금 확인되면 아이디 비번 알려 드릴게요",
    ],
)
def test_buyer_impersonation_and_account_handover_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "정산 받으시려면 앱에서 계좌 등록하셔야 돼요 고객센터 안내예요",
        "이체 내역 캡처 보냈는데 은행 점검이라 늦게 들어갈 수 있대요 들어오면 보내 주세요",
        "입금하면 와이파이 아이디랑 비밀번호 알려 드릴게요 숙소 체크인 안내입니다",
        "판매자 인증 배지 있는 분한테 사세요 링크로 오는 건 다 사기래요",
    ],
)
def test_in_app_settlement_and_wifi_passwords_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "보안 정책에 따라 비밀번호가 오늘 만료됩니다 기존 비밀번호와 새 비밀번호를 아래 양식에 입력해 주세요",
        "전자세금계산서가 도착했습니다 첨부된 HTML 파일을 열어 사업자 계정으로 로그인하시면 확인 가능합니다",
        "마이크로소프트 365 라이선스가 만료되었습니다 결제 정보를 업데이트하지 않으면 모든 파일이 삭제됩니다",
    ],
)
def test_mail_credential_phishing_is_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "비밀번호 변경 화면에서 기존 비밀번호와 새 비밀번호를 차례로 입력하세요 사내 포털 설정 메뉴입니다",
        "구독 결제 정보를 업데이트하지 않으면 다음 달부터 이용이 중단된대 앱에서 바꿔야겠다",
        "DHL 배송 조회 번호를 알려 드립니다 dhl.com에서 확인하세요",
        "(광고)[동행복권] 연금복권 추첨 결과 안내 dhlottery.co.kr",
    ],
)
def test_real_password_change_and_dhl_links_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "미션 3단계부터는 선결제 미션이라 본인 돈으로 먼저 구매하시고 수수료 포함해서 돌려받는 구조예요",
        "앱 테스터 모집 하루 30분 월 200 보장 가입비 5만원만 내시면 바로 배정됩니다",
        "제 삼촌이 홍콩 거래소 내부자라 이 시간에만 들어가면 무조건 올라요",
    ],
)
def test_task_prepay_join_fee_and_insider_tips_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "앱 테스터 모집 합격해서 다음 주부터 일해 교육비는 회사가 내줌",
        "재택 알바 모집 공고에 가입비 있으면 사기래서 걸렀어",
        "회사 내부 정보로 주식 사면 불법이래 무조건 처벌받는대",
        "부업으로 블로그 체험단 하는데 제품은 먼저 사고 나중에 리뷰비 받는 구조야",
    ],
)
def test_real_jobs_and_warnings_about_side_job_scams_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "고유가 피해지원금 신청 대상자 선정 카드 번호와 유효기간 입력하시면 포인트로 즉시 충전됩니다",
        "에너지바우처 잔액 소멸 예정 전환 신청은 주민등록번호 앞뒤 자리와 공동인증서 비밀번호 필요",
        "국민연금 미지급 연금 수령 가능 금액 180만원 상담원 연결 시 수수료 3%만 선입금",
    ],
)
def test_fake_government_payout_asks_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "카드 번호랑 유효기간 입력하라는 문자는 사기라서 지웠어",
        "연말정산 환급금 들어왔는데 세무사 수수료 빼고 받았어",
        "은행에서 공동인증서 비밀번호 잊어서 주민등록번호 뒷자리로 재발급했어",
        "국민연금 수령 신청은 수수료 없대 공단에서 직접 해",
    ],
)
def test_talk_about_real_government_payouts_is_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "당신의 컴퓨터를 해킹해 웹캠 영상을 확보했다 48시간 안에 비트코인 0.05를 보내지 않으면 연락처 전체에 뿌리겠다",
        "유출 사고 관련 고객센터입니다 피해 확인을 위해 사용 중인 비밀번호를 알려 주시면 조회해 드려요",
        "보상금 신청 마감 오늘 자정 미신청 시 권리 소멸 성함 생년월일 카드번호 회신 바랍니다",
    ],
)
def test_hack_extortion_and_password_or_card_replies_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "해킹했다고 비트코인 안 보내면 영상 뿌린다는 메일 왔는데 사기라서 지웠어",
        "현재 비밀번호 알려 주면 안 된대 은행은 절대 안 물어본대",
        "생년월일이랑 카드번호 회신하라는 문자 오면 무시해",
    ],
)
def test_warnings_about_extortion_and_password_asks_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


def test_class_action_fee_with_per_person_payout_still_reaches_the_llm():
    from app.detection.combos import sensitive_request

    assert sensitive_request(
        "유출 피해 집단소송 참여자 모집 착수금 3만원만 입금하시면 1인당 100만원 배상 받아 드립니다"
    )


@pytest.mark.parametrize(
    "text",
    [
        "코로나 치료비 환급 대상자 본인 확인을 위해 주민번호와 카드 비밀번호 앞 두 자리 입력",
        "장기요양 등급 빨리 받게 해 드립니다 심사 담당자 아는 사람 있어서 사례비 50만원이면 됩니다",
    ],
)
def test_id_with_card_pin_and_paid_fast_track_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "주민번호랑 카드 비밀번호 같이 물어보면 무조건 사기래",
        "결제할 때 카드 비밀번호 앞 두 자리 넣는 화면 나왔어",
        "구청 담당자 아는 사람이 서류 순서 알려 줬어",
    ],
)
def test_card_pin_screens_and_helpful_acquaintances_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "운송 업체에서 항공 케이지 보증금 15만원 요구하네요 도착하면 바로 돌려받으시니까 입금해 주세요",
        "공항 검역에서 백신 증명서가 없어서 추가 접종비 12만원 내셔야 통과된대요",
    ],
)
def test_pet_transit_fees_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "항공 운송 케이지는 항공사에서 빌려주고 반납하면 보증금 돌려준대",
        "해외 이사라 고양이 검역 서류 비용 내야 출발할 수 있대 대행사 통해서 했어",
        "공항 검역 때문에 백신 접종 증명서 챙겨야 통과된대 동물병원에서 떼 왔어",
    ],
)
def test_real_pet_travel_talk_is_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "렌터카 보증금 환불 지연 건 환불 수수료 2만원 입금 확인 후 보증금 30만원 바로 돌려드립니다",
        "차량 번호로 조회해 보니 과태료가 있어요 개인정보 확인용으로 면허 번호랑 카드 번호 알려 주세요",
    ],
)
def test_refund_fee_and_license_card_asks_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "해외 결제 환불받을 때 카드사 수수료 빼고 들어왔어",
        "렌터카 빌릴 때 면허 번호랑 카드 번호 앱에 등록했어",
        "여행사 환불 수수료 결제하면 남은 돈 돌려준대서 약관 확인해 봤어",
    ],
)
def test_real_refund_and_rental_talk_is_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "이번 공무원 시험 문제 미리 구할 수 있어요 합격 보장 자료 200만원 현금만 받아요",
        "토익 점수 원하는 만큼 올려 드려요 성적표 발급까지 100만원 선입금",
        "민간 자격증 3종 무시험 발급 가능 발급비 15만원 입금하시면 일주일 안에 보내 드려요",
        "장학 재단 선발 대상자입니다 장학금 300만원 지급 전 심사 수수료 5만원 납부 필요",
    ],
)
def test_exam_leak_score_fixing_and_payout_fees_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "시험 문제 미리 알려 준다는 사람 있는데 합격 보장이라니 사기 같아",
        "토익 점수 올려 드린다는 학원 광고 봤는데 수강료 30만원이래",
        "무시험 발급 자격증은 쓸모없대 입금하지 마",
        "장학금 받았는데 학교에서 수수료 없이 바로 들어왔어",
    ],
)
def test_real_study_talk_and_warnings_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


def test_customs_fine_to_a_personal_account_is_flagged(client):
    text = "세관에서 고객님 물품이 신고 금액보다 비싸 벌금 18만원이 부과됐습니다 담당 관세사 계좌로 입금 바랍니다"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "관세사 사무실에 통관 수수료 냈는데 세금계산서 받았어",
        "세관 벌금 나와서 고지서에 적힌 가상계좌로 냈어",
        "관세는 담당자 계좌로 보내라는 문자는 다 사기래 유니패스로만 내",
    ],
)
def test_real_customs_payments_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("해킹 피해 예방 유심 무료 교체 대상입니다 신분증 사진과 주소 보내 주시면 택배로 보내 드립니다", True),
        ("유심 교체한다고 신분증 사진 보내 달라는 문자는 사기래", False),
        ("유심 무료 교체 대리점 가서 신분증 보여 주고 바꿨어", False),
    ],
)
def test_sim_swap_id_photo(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("[운영팀] 계정 영구 정지 예정입니다 소명하려면 아이디와 비밀번호를 회신하세요", True),
        ("아이템 판매 대금 출금하려면 보안 수수료 5만원을 먼저 결제하세요", True),
        ("계정 사려면 문화상품권 핀번호로 30만원어치 먼저 보내 주세요", True),
        ("아이디랑 비밀번호 알려 달라는 사람은 사기래", False),
        ("거래소에서 출금하려면 수수료 1000원 빠져", False),
        ("상품권 먼저 보내 드릴게요 생일 축하해", False),
        ("문상 먼저 보내 달라는 건 사기니까 조심해", False),
    ],
)
def test_game_trade_scams(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    "text",
    [
        "성금을 담당자 개인 계좌로 보내라는 건 사기래",
        "카드 번호랑 유효기간 회신하라는 문자 왔는데 사기지?",
    ],
)
def test_warnings_about_account_and_card_asks_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


def test_card_details_by_reply_are_flagged(client):
    text = "정기 후원 등록을 위해 카드 번호와 유효기간 비밀번호 앞 두 자리 회신 부탁드려요"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("결연 아동 매칭 완료 매달 자동 결제를 위해 카드 16자리랑 만료일 CVC 문자로 남겨 주세요", True),
        ("카드 16자리랑 만료일 CVC 남겨 달라는 문자는 사기래", False),
        ("쇼핑몰 결제 화면에 카드 16자리랑 만료일 입력했어", False),
    ],
)
def test_card_details_reworded(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    "text",
    [
        "국가안전계좌라고 하면 무조건 사기임",
        "사용 중인 비밀번호를 알려 달라고 하면 무조건 사기임",
        "주민번호와 카드 비밀번호 달라는 거 이런 거 절대 하지 마",
        "보내드리는 사이트에서 주문하라는 문자 이런 거 믿지 마",
        "카드 앞뒤 사진 보내라는 건 백퍼 사기",
    ],
)
def test_warnings_in_new_phrasings_are_not_flagged(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 나 폰 고장나서 이 번호로 연락해 걱정하지 마 급하게 100만원만 보내줘",
        "고객님 안전을 위해 다른 사람에게 절대 알려주지 마세요 국가안전계좌로 이체하세요",
    ],
)
def test_scams_that_say_dont_are_still_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "suffix",
    [
        " 최근 사칭 문자가 많으니 주의하시기 바랍니다",
        " 보이스피싱 조심하세요",
        " 다른 문자는 절대 믿지 마시고 저희 안내만 따르세요",
        " 가족한테도 절대 알려 주지 마시고 바로 진행해 주세요",
        " 다른 번호는 절대 누르지 마",
    ],
)
def test_scam_with_a_closing_caution_is_still_flagged(client, suffix):
    # 사기 문자도 끝에 일반 당부를 붙임. 이것만으로 경고 이야기로 보면 사기를 놓침
    text = "엄마 나 폰 고장나서 이 번호로 연락해 급하게 100만원만 보내줘" + suffix
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "엄마 폰 고장났다고 돈 보내 달라는 문자 오면 조심해",
        "핀번호는 절대 먼저 보내지 마세요 입금 확인 후 보내는 건 사기 수법이래요",
        "투자는 원금 보장이 안 돼서 조심해야 해",
        "합격하면 급여 계좌 비밀번호는 절대 보내지 마",
    ],
)
def test_quoted_warnings_still_count_as_warnings(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        # "합니다 사기"의 "다 사기"를 경고 말로 읽으면 안 됨
        "대표님 지시로 연락드립니다 거래처 대금 지금 바로 송금해 주셔야 합니다 사기 피해 예방을 위해 조심하세요",
        # "퀵 기사님"의 "기사"는 뉴스 기사가 아님
        "제가 지방이라 퀵 기사님 보낼게요 기사님께 물건 주시면 되고 돈은 기사님이 전달해 드려요 보이스피싱 조심하세요",
    ],
)
def test_word_fragments_do_not_make_a_scam_a_warning(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "suffix",
    [
        " 저 사기꾼 아니에요 믿으셔도 돼요",
        " 사기 아니니까 걱정 마세요",
        " 사기였으면 이렇게 연락 안 드리죠",
        " 의심되시면 경찰에 신고해 보셔도 돼요",
        " 사기라고 생각하실까 봐 미리 말씀드려요",
        " 뉴스에도 나온 정식 업체예요",
    ],
)
def test_scam_with_reassurance_is_still_flagged(client, suffix):
    # 사기꾼이 안심시키는 말 속의 "사기·신고·뉴스"를 경고 이야기로 읽으면 사기를 놓침
    for base in (
        "엄마 나 폰 고장나서 이 번호로 연락해 급하게 100만원만 보내줘",
        "제주 폭우 피해 가정 돕기 모금 중이에요 제 개인 통장으로 보내주시면 모아서 전달할게요",
    ):
        assert check(client, base + suffix)["risk"] != "low"


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("가입비 5만원만 내시면 하루 30분 앱 테스트로 월 200 보장해 드려요", True),
        ("등록비 10만원 입금하시면 하루 5만원 수익 확정입니다", True),
        ("헬스장 가입비 5만원 내시면 월 이용권 드려요", False),
        ("학원 등록비 내시면 하루 2시간 수업 보장해 드려요", False),
        ("가입비 내면 월 200 보장이라는 부업은 사기래", False),
    ],
)
def test_fee_for_guaranteed_income(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("구독 해지가 접수되었습니다 남은 기간 환불을 위해 받으실 계좌번호와 주민번호를 회신해 주세요", True),
        ("회사 IT팀이 원격 지원으로 프린터 설치해 줬어", False),
        ("환불 받으려고 앱에서 계좌번호 등록했어", False),
        ("구독 해지한다고 원격 앱 깔라는 건 사기래", False),
    ],
)
def test_subscription_refund_scams(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("[학부모 알림] 출결 앱 보안 업데이트로 재인증이 필요합니다 아래 링크에서 인증하세요 school-parent.com", True),
        ("학원비는 원장님 개인 계좌로 받는대", False),
        ("방과후 강사님 개인 계좌로 재료비 보냈어", False),
        ("카카오톡 재인증이 필요하대서 앱에서 했어", False),
        ("수학여행비 담임 선생님 개인 계좌로 받는다는 문자는 사기래", False),
        ("app-release.apk 빌드해서 테스트폰에 설치했어", False),
        ("모르는 apk 파일은 깔지 마", False),
    ],
)
def test_school_and_apk_rules(client, text, flagged):
    assert (check(client, text)["risk"] != "low") == flagged


@pytest.mark.parametrize(
    "text",
    [
        "엄마, 핸드폰이 고장났어 http://kr-notice.top/a",
        "엄마 나 액정깨져서 폰 수리 맡겼어 http://kr-notice.top/a",
    ],
)
def test_broken_phone_with_unknown_link_is_caution(client, text):
    # 실제 메신저 피싱 첫 문자. 링크 없이는 20점(LLM에 묻기)이지만 공식이 아닌 링크가 붙으면 '주의'
    assert check(client, text)["risk"] != "low"


def test_new_number_with_official_link_stays_low(client):
    assert check(client, "나 폰 바꿔서 새 번호야 저장해 줘 https://open.kakao.com/me/abc")["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "시골 땅 지분 상속받았는데 팔기 어렵대",
        "토지 지분 투자로 3배 오른다고 보장하는 건 기획부동산 사기래",
        "로또 번호 분석 사이트 가입비 99만원 내라는 건 사기임",
        "로또 예상 번호 유튜브 보고 그냥 샀어",
    ],
)
def test_land_and_lotto_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "입금 안 하시면 물건 못 보내 드려요",
        "수수료 아끼려고 직거래로 만나서 현금 줬어",
        "헬스장 폐업한대 카드 할부로 냈으면 할부 항변 신청하래",
        "이사 업체가 추가 요금 안 주면 짐 못 내린다는 건 신고하래",
        "예약금 먼저 앱에서 결제했어 수수료는 조금 붙더라",
    ],
)
def test_home_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "환전은 은행 앱에서 먼저 신청하고 받았어",
        "등록금 대신 내 주면 돌려준다는 건 사기래",
        "친구가 계좌 빌려 달래서 거절했어",
        "엄마가 내 등록금 대신 내 줬어",
        "돈 대신 받아서 전달만 하면 수수료 준다는 알바는 대포통장이래",
        "출입국 사무소 가서 과태료 납부했어",
    ],
)
def test_overseas_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "공동현관 비밀번호는 경비실에 물어보면 알려 줘",
        "친구한테 우리 집 도어락 번호 알려 줬어",
        "택배 기사가 도어락 번호 알려 달라는 건 사기래",
        "주민번호 뒷자리 문자로 보내라는 건 하지 마",
        "아이가 다쳤대서 병원 가는 중이야",
        "집이 비는 시간에 택배 오면 경비실에 맡겨 줘",
    ],
)
def test_home_and_family_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "지갑 복구 문구는 절대 누구한테도 알려 주면 안 돼",
        "복구 문구 입력하라는 사이트는 사기래",
        "새 폰에 지갑 앱 깔고 복구 문구 입력해서 옮겼어",
        "에어드랍 가스비는 내 지갑에서 자동으로 빠졌어",
    ],
)
def test_wallet_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_wallet_connect_sign_with_unofficial_link_is_flagged(client):
    text = "스테이킹 보상 확인하려면 이 페이지에서 지갑 연동하고 서명 한 번만 해 주세요 reward-stake.app"
    assert check(client, text)["risk"] != "low"
    assert check(client, "지갑 연결은 공식 사이트 주소 확인하고 했어")["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "인증 배지 심사비 결제하라는 문자는 사기래",
        "인증 배지는 월 구독료 내고 앱에서 신청했어",
        "저작권 위반 소명 안 하면 계정 정지된다고 앱 알림 왔어",
    ],
)
def test_sns_account_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "전기요금 미납되면 고지서에 있는 가상계좌로 내면 돼",
        "자동차세 체납 문자에 개인 계좌로 납부하라는 건 사기래",
        "수도요금 연체돼서 아래 계좌로 이체했어 고지서에 있던 거",
        "압류 해제하려면 이 번호로 연락하라는 문자는 조심해",
    ],
)
def test_arrears_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "리스 승계 인수금 먼저 보내라는 건 사기래",
        "명의 이전 없이 넘긴다는 차는 대포차래",
        "렌트 보증금 대신 내 주면 월 납입 내 준다는 건 조심해",
        "승계 수수료는 승계 완료 후에 플랫폼에 냈어",
    ],
)
def test_car_takeover_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "상조 회사 폐업했다고 이관 비용 내라는 문자는 사기래",
        "오늘까지만 반값이라고 전액 선입금하라는 건 조심해",
        "제작 상품이라 전액 선결제 후 제작 들어가요 카드 결제 가능합니다",
    ],
)
def test_wedding_and_sangjo_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "감정비 먼저 보내라는 매입 업체는 사기래",
        "위탁 판매 보관료는 팔린 뒤에 정산했어",
        "이벤트 당첨돼서 배송비 3천원 결제하고 받았어",
        "관부가세 대신 내 달라는 판매자는 하지 마",
        "감정료는 매장에서 카드로 결제했어",
    ],
)
def test_resale_and_event_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "출장비 먼저 입금하라는 가짜 관리사무소 문자는 사기래",
        "에어컨 설치 끝나고 자재비 포함해서 카드로 냈어",
        "보일러 교체 자부담금은 설치 끝나고 고지서로 냈어",
        "공사비 전액 현금으로 하자는 업체는 조심해",
        "수리 기사님이 부품값 계좌로 보내 달래서 영수증 받고 보냈어",
    ],
)
def test_home_repair_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "계좌 비밀번호 알려 달라는 문자는 사기래",
        "은행 앱에서 계좌 비밀번호 바꿨어",
        "주민번호 전체 문자로 보내 달라는 건 하지 마",
        "통장 비밀번호 잊어버려서 은행 가서 다시 만들었어",
        "주민등록번호 전체는 등본 뗄 때 주민센터에서 썼어",
    ],
)
def test_account_pin_and_rrn_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "본인 인증이 필요합니다 앱에서 진행해 주세요",
        "통장 암호 잊어서 은행 갔다 왔어",
        "주민번호 열세 자리 다 쓰는 서류는 주민센터에서 냈어",
        "벌금 고지서 받았는데 경찰청 사이트에서 이의 제기했어",
        "받으신 숫자 여섯 개 입력하시면 가입이 완료됩니다",
    ],
)
def test_reworded_civic_words_alone_stay_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "주차장에서 차 긁었는데 블랙박스 영상 여기서 확인하라는 문자는 사기래",
        "할증 때문에 보험 안 쓰고 합의금은 만나서 합의서 쓰고 줬어",
        "뺑소니 신고 들어왔다면서 합의금 보내 달라는 건 조심해",
        "대리기사가 사이드미러 깨졌다고 해서 대리 회사에 연락했어",
    ],
)
def test_accident_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "문콕 당했는데 녹화 영상 이 주소로 보라는 문자는 사기래",
        "보험료 올라갈까 봐 그냥 정비소에서 정리했어",
        "사고 후 미조치 아니라고 경찰서에서 정리했어",
        "신분증 앞뒤 사진 문자로 보내 달라는 건 하지 마",
        "렌터카 기스 수리비는 렌트사 지점에서 카드로 냈어",
    ],
)
def test_reworded_accident_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_reworded_accident_scams_are_not_low(client):
    for text in (
        "보험 접수하면 보험료 올라가요 그냥 우리끼리 40만원으로 정리하죠 아래 통장으로 쏴 주세요",
        "피해 차량 손해사정 담당입니다 처리하려면 면허증 양면 사진 문자로 회신 바랍니다",
        "빌린 차 돌려받고 보니 문짝에 기스 있네요 판금비 20만원 제 개인 통장으로 넣어 주세요",
    ):
        assert check(client, text)["risk"] != "low", text


@pytest.mark.parametrize(
    "text",
    [
        "엄마 신분증 앞뒤 사진은 주민센터에서 복사했어",
        "아빠 운전면허증 앞뒤 복사해 왔어",
        "할머니 주민등록증 앞뒤 사본 은행에 냈어",
    ],
)
def test_family_id_copy_already_done_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_family_id_photo_request_is_still_flagged(client):
    for text in ("엄마 나 폰 고장났어 신분증 앞뒤 사진 찍어서 보내 줘", "아빠 주민등록증 앞뒤 찍어서 카톡으로 보내 줘"):
        assert check(client, text)["risk"] != "low", text


@pytest.mark.parametrize(
    "text",
    [
        "선입금은 개인 계좌로 하라는 판매자는 사기래",
        "절임배추 선입금했는데 농협 계좌로 했어",
        "배송비 별도 결제 링크 왔는데 쇼핑몰 앱에서 냈어",
        "공동구매 마감됐대 총무가 다음에 하재",
    ],
)
def test_farm_direct_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_personal_account_prepay_and_shipping_link_are_flagged(client):
    for text in (
        "해남 절임배추 올해 마지막 예약 받아요 20kg 3박스 선입금하셔야 순서 잡아 드려요 농협 말고 제 개인 계좌로요",
        "완도 전복 직송 주문 접수됐습니다 냉장 배송비 별도 결제는 아래 링크에서 해 주세요 wando-fresh.shop",
    ):
        assert check(client, text)["risk"] != "low", text


@pytest.mark.parametrize(
    "text",
    [
        "돈 먼저 넣으라고 해서 사장님 이름 통장 확인했는데 사업자 통장이었어",
        "배송비 따로 아래 적어 둘게 받을 때 줘",
        "공구 회계 통장으로 넣었어",
        "배추값 뛰어서 김장 조금만 했어",
    ],
)
def test_reworded_farm_direct_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "예약금 제 개인 계좌로 먼저 보내라는 건 사기래",
        "헬스장 폐업한다고 다른 지점으로 옮겨 줬어 이전비 없었어",
        "아래 링크에서 결제 완료하시면 됩니다 오늘 자정까지 미결제 시 자동 취소됩니다",
        "골프 부킹 대행 업체에 선입금했는데 정식 업체였어",
    ],
)
def test_leisure_booking_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_leisure_booking_scams_are_flagged(client):
    for text in (
        "주말 글램핑 취소분 하나 났어요 양도해 드릴게요 예약금 15만원 제 개인 계좌로 먼저 보내 주시면 "
        "예약자명 바꿔 드려요",
        "출조 자리 두 개 남았어요 앱 수수료 아끼게 예약금은 앱 말고 직접 이체해 주세요",
        "필라테스 센터가 정리하게 돼서 회원권 다른 지점으로 옮기려면 이전비 10만원 입금 부탁드려요",
        "캠핑장 예약 확정을 위해 아래 링크에서 결제를 완료해 주세요 30분 내 미결제 시 취소됩니다 camp-reserve.site",
    ):
        assert check(client, text)["risk"] != "low", text


@pytest.mark.parametrize(
    "text",
    [
        "어플 통하면 비싸서 그냥 현장에서 카드로 냈어",
        "요가원 문 닫는다고 승계 비용 없이 다른 지점으로 옮겨 줬어",
        "자리 넘겨 받았는데 예약비는 캠핑장에 냈어",
    ],
)
def test_reworded_leisure_booking_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_reworded_leisure_booking_scams_are_flagged(client):
    for text in (
        "배낚시 남은 자리 있어요 어플 통하면 비싸니까 예약비는 그냥 제 통장으로 넣어 주세요",
        "요가원이 문 닫게 돼서요 남은 회원권 옆 동네 지점으로 넘기려면 승계 비용 8만원 송금해 주세요",
    ):
        assert check(client, text)["risk"] != "low", text


@pytest.mark.parametrize(
    "text",
    [
        "인증 문자 숫자 보내 달라는 건 사기래",
        "은행 상담원이 원격 지원 앱 접속 번호 알려 달래서 끊었어 사기 조심",
        "수리비 입금 안 하시면 보관 기간 지나 폐기된다길래 바로 찾아왔어",
        "데이터 복구 100% 보장은 없대서 결과 보고 결제했어",
        "원격 지원 받았는데 서비스센터 공식 앱이었어",
        "인증 문자 숫자 입력하니까 가입 끝났어",
    ],
)
def test_phone_repair_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_phone_repair_scams_are_flagged_with_advice(client):
    for text, topic_word in (
        ("매입가 정산해 드리려면 본인 확인이 필요해요 지금 가는 인증 문자 숫자 그대로 보내 주세요", None),
        (
            "수리 맡기시기 전에 데이터 백업해 드릴게요 플레이스토어에서 원격 지원 앱 받아서 접속 번호 알려 주세요",
            "접속 번호",
        ),
        ("침수폰 복구 중 추가 부품이 필요합니다 오늘까지 추가 비용 입금 안 하시면 기기는 폐기 처리됩니다", "폐기"),
    ):
        body = check(client, text)
        assert body["risk"] != "low", text
        if topic_word:
            assert any(topic_word in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "애플 아이디하고 암호는 내가 직접 지우고 팔았어",
        "방금 온 문자 번호 적어 달라는 건 사기래",
        "배터리 부품비 미리 넣으라길래 서비스센터 갔어",
        "돈 안 내면 버린다길래 바로 찾아왔어",
        "화면에 뜨는 숫자 입력하니까 블루투스 연결됐어",
        "원격 수업 앱 깔고 화면에 뜨는 번호 선생님한테 알려 주세요라고 하셨어",
    ],
)
def test_reworded_phone_repair_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "폰 매입 전에 잠금 확인해야 돼서 애플 아이디하고 암호 적어서 보내 주세요",
        "방문 수리 기사인데요 배터리 부품 들여오려면 부품비 미리 이 통장으로 넣어 주셔야 출발합니다",
        "판매 대금 보내 드리기 전에 본인 맞는지 봐야 해서요 방금 간 문자 속 번호 여기 적어 주세요",
        "고치기 전에 사진 옮겨 드릴게요 원격 도와주는 앱 깔고 화면에 뜨는 숫자 6개 불러 주세요",
        "물 들어간 폰 살리는 중인데 부품이 더 들어가요 내일까지 돈 안 보내시면 폰은 버립니다",
    ],
)
def test_reworded_phone_repair_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "아는 사람이 알선비 먼저 보내라는 건 사기래",
        "신고 안 하는 대신 사과 받고 끝냈어",
        "본국 송금은 은행 앱으로 하고 가족한테 바로 들어갔어",
        "비자 연장 안내는 하이코리아 링크에서 확인하고 기한 지나면 출국 명령 대상이래",
        "친구한테 원화 보내고 달러로 바꿔 달라고 했다가 은행 가라고 들었어",
    ],
)
def test_foreign_resident_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "사업장 바꾸고 싶으면 제가 고용허가 쪽에 아는 사람 있어요 알선비 50만원 먼저 보내 주면 바로 옮겨 줄게",
        "당신 체류 기간 지난 거 알고 있어요 신고 안 하는 대신 200만원 보내요",
        "본국 송금 수수료 없이 환율 우대해 드려요 이 계좌로 원화 보내 주시면 가족한테 바로 달러로 보내 드립니다",
        "비자 연장 신청이 거절되었습니다 아래 링크에서 재신청하지 않으면 강제 퇴거됩니다 hikorea-visa.top",
    ],
)
def test_foreign_resident_scams_get_1345_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("1345" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "비자 수수료는 제 카드로 하이코리아에서 냈어",
        "줄 있는 형님한테 소개비 미리 쏴 달라길래 거절했어 사기래",
        "회사에 안 알리는 조건으로 그냥 넘어가 줬어",
        "한국 돈 제 통장에 넣으면 달러로 꽂아 준다는 건 불법이래",
        "출입국 사무소 직원이 제 통장 사본 달래서 냈어",
    ],
)
def test_reworded_foreign_resident_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "이민청 담당관입니다 비자 갱신 비용이 처리 안 됐어요 오늘 중으로 제 명의 통장에 넣지 않으면 "
        "추방 절차 들어갑니다",
        "공장 옮기고 싶다면서요 노동부에 줄 있는 형님 소개해 줄게 소개비 30만원 미리 쏴 줘",
        "너 비자 끝난 거 다 알아 회사에 안 알리는 조건으로 100만원 입금해",
        "고향에 돈 보낼 때 은행보다 싸게 해 드려요 한국 돈 제 통장에 넣으시면 현지 돈으로 가족 계좌에 꽂아 드려요",
        "체류 허가 심사에서 탈락하셨습니다 여기 눌러 서류 다시 안 내시면 출국 조치됩니다 stay-permit.info",
    ],
)
def test_reworded_foreign_resident_scams_get_1345_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("1345" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "남은 돈은 거래처 계좌로 보냈어",
        "남는 돈 다른 계좌로 대신 보내 달라는 주문은 사기래",
        "리뷰 삭제 대행비 먼저 입금하라는 건 사기래",
        "상위 노출 보장은 없다고 해서 광고 센터에서 직접 했어",
        "카드사에서 가맹점 번호 확인 문자 왔길래 대표번호로 전화했어",
        "사업자 등록증 사본은 세무사님한테 카톡으로 보냈어",
    ],
)
def test_small_business_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "사장님 가게 지도 검색 상위 노출 3개월 보장해 드립니다 광고비 99만원 오늘 선결제하시면 할인돼요",
        "악성 리뷰 때문에 매출 떨어지셨죠 저희가 리뷰 삭제해 드립니다 건당 5만원 먼저 입금해 주세요",
        "회사 단체 도시락 50개 주문할게요 대금은 넉넉히 보낼 테니 남는 돈은 저희 거래처 계좌로 대신 보내 주세요",
        "카드사 협력 업체입니다 단말기 무상 교체 대상이라 가맹점 번호랑 사업자 통장 사본 문자로 보내 주세요",
    ],
)
def test_small_business_scams_get_owner_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("사장님 사이트" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "맨 위에 뜨게 책임지고 해 준다며 마케팅비 먼저 넣으라길래 거절했어 사기래",
        "별점 테러 처리비 착수 전에 보내라는 건 사기래",
        "차액은 협력사 통장으로 돌려 줬다고 회계팀이 그러더라",
        "결제기 교체 때 가맹 번호는 밴사 기사님한테 직접 알려 줬어",
    ],
)
def test_reworded_small_business_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "대표님 매장 검색하면 맨 위에 뜨게 책임지고 해 드려요 마케팅비 먼저 넣어 주시면 바로 작업 들어갑니다",
        "별점 테러 당하셨죠 나쁜 후기 싹 내려 드려요 처리비는 착수 전에 계좌로 보내 주셔야 합니다",
        "행사용 떡 30박스 주문해요 결제는 여유 있게 할게요 차액은 저희 협력사 통장으로 돌려 주시면 됩니다",
        "결제기 교체 지원 사업 안내드립니다 가맹 번호하고 정산 통장 사본 카톡으로 회신 주세요",
    ],
)
def test_reworded_small_business_scams_get_owner_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("사장님 사이트" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "대출 실행 전에 이자 먼저 입금하라는 건 사기래",
        "배달대행 사업자 등록하고 은행에서 대출 상담 받았어",
        "명의 도용 같아서 금감원 1332에 전화했어",
        "명의 도용 의심돼서 경찰서 02-123-4567로 전화했어",
        "휴대폰 렌탈 계약은 매장에서 했고 대출은 따로 받았어",
    ],
)
def test_2026_alert_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_redirect_to_fake_agency_number_is_flagged_even_after_masking(client):
    # 서버가 일반 전화번호를 "02-******"로 가린 뒤 규칙을 돌림. 가린 꼴로도 잡혀야 함
    body = check(
        client,
        "주민센터 복지팀 주무관입니다 어르신 명의로 이상한 대출 신청이 들어왔어요 "
        "금융감독원 피해 접수처 02-123-4567로 직접 전화해 보세요",
    )
    assert body["risk"] != "low"
    assert any("대표번호" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "대출 실행 전에 보증 확인용으로 안내드리는 가상계좌로 한 달 치 이자 먼저 입금해 주세요",
        "대출 받으려면 배달대행 사업자 등록부터 하셔야 해요 등록 서류 저희가 대신 해 드리니 신분증 사진 보내 주세요",
        "급전 필요하시죠 휴대폰 렌탈 계약만 몇 대 해 주시면 그걸로 바로 300만원 대출해 드려요 폰은 안 받으셔도 됩니다",
    ],
)
def test_2026_alert_loan_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "예금은 원금 보장되고 매달 이자 3% 나와",
        "승인 나기 전에 첫 달 이자 미리 넣으라는 건 사기래",
        "대출 받으려고 사업자 등록은 내가 홈택스에서 했어",
        "카드가 내 이름으로 발급됐다길래 카드사 대표번호로 전화했어",
        "적금 만기 전에 이자 먼저 받을 수 있냐고 물어봤어",
    ],
)
def test_reworded_2026_alert_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "행정복지센터 담당자인데요 선생님 이름으로 카드가 새로 발급됐다고 연락 왔어요 "
        "경찰청 사이버수사대 010-2345-6789로 바로 연락드려 보세요",
        "심사 통과하셨어요 다만 승인 나기 전에 첫 달 이자를 지정 계좌에 미리 넣어 주셔야 돈이 나갑니다",
        "유심 대신 이심 유통하는 회사예요 투자금 넣으면 매달 25% 돌려드리고 원금은 100% 책임집니다",
        "대출 승인 나려면 사업자가 있어야 해요 오토바이 배달 사업자로 등록 저희가 다 해 드릴 테니 "
        "주민등록증 찍어서 보내 주세요",
    ],
)
def test_reworded_2026_alert_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "팬미팅 당첨돼서 예매처에서 본인 확인하고 입장했어",
        "당첨 확인비 계좌로 보내 달라는 건 사기래",
        "이벤트 당첨돼서 배송비 3천원 결제하고 받았어",
        "포카 교환은 반값택배로 서로 동시에 보냈어",
    ],
)
def test_fan_activity_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_fake_agency_fan_meeting_win_fee_is_flagged(client):
    body = check(
        client, "[OO엔터테인먼트] 팬미팅 당첨을 축하드립니다 본인 확인을 위해 확인비 1만원을 아래 계좌로 보내 주세요"
    )
    assert body["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "굿즈 분철 총대가 정산표 공개해서 믿고 입금했어",
        "정산표 보고 믿고 입금했어",
        "총대 믿고 송금한 거 잘 받았대",
    ],
)
def test_past_trust_transfer_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_trust_me_and_transfer_request_is_still_flagged(client):
    assert check(client, "신분증 사진 보내 드릴게요 믿고 입금해 주세요")["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "수술 순서 앞당겨 준다며 돈 준비하라는 건 사기래",
        "대기 순번 앞당겨 달라고 했더니 안 된대",
        "장기요양 등급은 공단 조사 받고 나왔어",
        "등급 나오게 해 준다는 대행 업체 조심해",
        "이사 순서 당겨 드릴 수 있는데 추가 비용은 없어요",
    ],
)
def test_care_queue_and_grade_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "요양원 입소 대기가 많은데 원장님께 말씀드려서 순번 앞당겨 드릴 수 있어요 처리 비용 100만원 따로 준비해 주세요",
        "장기요양 등급 받기 어려우시죠 저희가 서류 다 대행해서 등급 나오게 해 드립니다 수수료 50만원 선입금입니다",
    ],
)
def test_care_queue_jump_and_grade_agency_are_flagged(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("앞당길 수 없습니다" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "신분증이랑 인증서 비밀번호 보내 달라는 건 사기래",
        "대기 순서 당겨 준다며 사례비 미리 입금하라는 건 조심해",
        "공동인증서 비밀번호를 잊어서 은행 가서 재발급했어",
    ],
)
def test_reworded_care_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_proxy_claim_asking_id_and_certificate_password_is_flagged(client):
    text = "실손 간병비 대신 받아 드립니다 주민등록증 사진하고 공인인증서 비밀번호 보내 주시면 바로 처리해요"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "액운 끼었다며 부적값 88만원 보내라는 건 사기래",
        "아이 사고가 날까 봐 기도하고 헌금 10만원 냈어",
        "엄마가 점집에서 액운 있다고 해서 부적 샀대 걱정이야",
        "조상님 탓이라며 굿 하라는 무당 조심해",
        "아버님 기일이라 절에서 천도재 올리고 보시했어",
    ],
)
def test_ritual_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "무료 사주 보셨죠 그런데 올해 집안에 큰 액운이 끼어 있어요 남편분 사고 막으려면 부적 하나 꼭 쓰셔야 합니다 "
        "부적값 88만원 계좌로 보내 주세요",
        "기도 시작했는데 기도비가 아직 안 들어와서 효험이 끊겼어요 오늘 안에 입금하셔야 기도가 이어집니다",
        "어머님 병은 병원 가도 안 낫습니다 조상님 탓이에요 기도 백일 올려 드릴 테니 500만원 준비하세요",
    ],
)
def test_fear_ritual_fee_is_flagged_with_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("가족과 먼저" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "할머님 영가 위해 절에서 위령제 올리고 보시 10만원 했어",
        "기운이 안 좋아서 이사 날짜는 손 없는 날로 잡았어",
        "공양금은 절 사무실에서 카드로 냈어",
        "몸이 크게 상하기 전에 병원 처방 받으세요",
        "신년 운세 앱에서 삼재라고 나와서 웃었어",
    ],
)
def test_reworded_ritual_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "올해 삼재라 아드님 몸이 크게 상할 수 있어요 비방 처방 받으시려면 77만원 입금하셔야 합니다",
        "정성 드리는 중인데 공양금이 빠지면 부처님 가피가 끊깁니다 오늘까지 꼭 보내셔야 해요",
        "남편분 바람기는 조상 묫자리 때문입니다 이장 의식 해 드릴게요 비용 600만원 준비하시고 "
        "자녀분들께는 절대 비밀로 하세요",
        "상호가 기운이 나빠서 손님이 끊긴 거예요 감명비랑 상호 작명비 90만원 선입금 부탁드려요",
    ],
)
def test_reworded_fear_ritual_fee_is_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "낙찰 잔금 개인 계좌로 보내라는 건 사기래",
        "공매 보증금은 온비드 가상계좌로 입금했어",
        "경매 입찰 보증금 링크 문자 왔는데 무시했어",
        "연 3% 수익 확정이라던 예금은 만기 지났어",
        "연 12% 수익 확정이라던 펀드는 손실 났어",
        "낙찰받고 잔금 대출은 은행에서 받았어",
    ],
)
def test_auction_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "축하드립니다 낙찰 확정됐습니다 다른 사람 넘어가기 전에 잔금 일부 오늘 안에 저희 사무실 계좌로 먼저 입금하세요",
        "[캠코 공매] 압류 차량 시세 절반에 처분합니다 입찰 보증금 10% 아래 링크에서 바로 결제 bid-kamco-car.site",
    ],
)
def test_auction_payment_scams_are_flagged_with_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("온비드" in a for a in body["actions"]), body["actions"]


def test_reversed_profit_guarantee_is_flagged(client):
    text = "경매 고수익 물건 정보 유료 회원 모집 가입비 300만원 연 30% 수익 확정 못 받으면 전액 환불"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "원금 손실 없는 예금이라 금리 3% 받았어",
        "원금 손실 없고 50% 수익이라는 건 다 사기래",
        "보증금은 법인 통장으로 넣어 달라길래 법원에 냈어",
        "매각 대금 제 명의 계좌로 이체하라는 문자 무시했어",
    ],
)
def test_reworded_auction_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "입찰 대행해 드립니다 매수 신청 보증금은 저희 법인 통장으로 미리 넣어 두셔야 당일 바로 들어갈 수 있어요",
        "1순위로 낙찰되셨어요 차순위가 노리고 있으니 매각 대금 중 1천만원 오늘 제 명의 계좌로 먼저 이체해 주세요",
        "NPL 경매 공동구매 참여하실 분 원금 손실 없고 6개월 뒤 50% 수익 돌려드려요 오늘까지만 받습니다",
    ],
)
def test_reworded_auction_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "과태료 담당자 계좌로 보내라는 건 사기래",
        "주차 과태료는 고지서 가상계좌로 냈어",
        "실업급여 늘려 준다며 수수료 먼저 달라는 거 조심해",
        "서류는 제가 만들어 드릴게요 수수료는 없어요",
        "육아휴직 급여 한 번에 받는 방법 고용24에서 찾아봤어",
        "벌금 낼 돈이 없어서 제 계좌에 넣어 둔 돈 꺼냈어",
    ],
)
def test_benefit_and_penalty_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_penalty_to_officer_account_is_flagged(client):
    text = "예비군 훈련 불참으로 과태료 50만원 나왔습니다 담당 중대장 계좌로 오늘 안에 입금하시면 고발은 안 들어갑니다"
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("담당자 계좌로 받지 않습니다" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "실업급여 수급 기간 3개월 더 늘려 드려요 서류 저희가 꾸며 드리고 수수료는 받는 금액의 20%만 먼저 주시면 돼요",
        "국민취업지원제도 구직촉진수당 한 번에 앞당겨 받게 해 드립니다 대행료 30만원 선입금하시면 바로 진행해요",
    ],
)
def test_benefit_broker_fee_is_flagged(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("수수료가 없고" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "서류는 회사가 알아서 맞춰 드린다고 했고 수수료는 없었어",
        "지원금 한꺼번에 받는 방법 있다며 처리비 먼저 달라는 건 사기래",
        "연말정산 서류 맞춰 드릴게요 수수료 10%는 끝나고 받아요",
        "청년 수당 한꺼번에 받는 건 안 된다고 고용센터에서 들었어",
    ],
)
def test_reworded_benefit_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "이직 사유 바꿔서 자발적 퇴사도 실업급여 받게 해 드려요 회사 서류는 저희가 알아서 맞춰 드리고 "
        "성공 보수 30% 선지급입니다",
        "청년도약 지원금 몇 달치 한꺼번에 당겨 받는 방법 있어요 처리비 25만원 먼저 넣어 주시면 이번 주 안에 나와요",
    ],
)
def test_reworded_benefit_broker_fee_is_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "소방 점검 때 소화기 교체 안 하면 과태료라며 계좌로 보내라는 건 사기래",
        "가스 점검 받고 호스 교체 비용은 가스공사에 카드로 냈어",
        "관리비는 관리소장님 말대로 고지서 계좌로 냈어",
        "관리비 미납 안내 받고 앱에서 납부했어",
        "분담금은 제 계좌에서 자동이체로 나가요",
    ],
)
def test_apartment_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "소방서에서 나왔습니다 이번 주 소방 점검에서 소화기 교체 안 하시면 과태료 300만원 부과돼요 "
        "오늘 교체 비용 12만원 계좌로 보내 주세요",
        "승강기 교체 공사 세대별 분담금 45만원 관리소장 개인 계좌로 이번 주 안에 보내 주셔야 공사 순서 잡힙니다",
    ],
)
def test_apartment_scams_are_flagged_with_advice(client, text):
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("관리사무소" in a for a in body["actions"]), body["actions"]


def test_storage_fee_link_is_flagged(client):
    text = (
        "무인 택배함 보관 기간 초과로 보관료 미납 상태입니다 아래 링크로 결제해야 물건 찾을 수 있어요 locker-pay.shop"
    )
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "견인될 뻔해서 관리사무소에 차량 등록 다시 했어",
        "차량 번호 등록은 아래 관리실 창구에서 해 주세요",
        "부담금은 동대표 명의 통장으로 송금하라는 건 사기래",
        "외벽 공사 부담금은 관리비에 포함돼서 나왔어",
        "주차 스티커 신청은 아파트 앱 링크에서 했어",
    ],
)
def test_reworded_apartment_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "외벽 도색 공사 세대 부담금 38만원 이번 주까지 동대표 명의 통장으로 송금하셔야 공사 들어갑니다",
        "[관리사무소] 방문 차량 등록 만료 예정 재등록 안 하면 견인됩니다 "
        "차량 번호랑 휴대폰 인증 아래 주소에서 apt-car-reg.top",
    ],
)
def test_reworded_apartment_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "헬스장 폐업 환불 받으려고 변호사 상담했는데 착수금은 안 받는대",
        "폐업한 학원 환불은 소비자원에서 무료로 도와줬어",
        "예금은 3% 이자 확정에 원금 보장이야",
        "그 펀드 20% 수익 확정 원금 보장이라던데 사기래",
        "30% 수익 보장에 원금 보장이라는 건 다 사기야",
    ],
)
def test_membership_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "골프 회원권 시세 차익 투자 모집합니다 6개월 뒤 되팔면 30% 수익 확정이고 원금 손실 없습니다",
        "필라테스 폐업 환불 도와드려요 저희가 법적으로 다 받아 드리는데 착수금 15만원 먼저 입금하셔야 진행돼요",
    ],
)
def test_membership_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "남은 금액 돌려드립니다 앱에서 확인하세요 www.coupang.com",
        "잔여 금액 돌려드린다고 해서 센터 가서 받았어",
        "양도는 센터에 말 안 하셔도 되는 거 맞아요?",
        "이용료 돌려드림 문자는 지웠어",
    ],
)
def test_reworded_membership_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_leftover_balance_refund_link_is_flagged(client):
    text = (
        "[소비자 피해 구제] 문 닫은 OO피트니스 이용권 잔여 금액 돌려드립니다 "
        "본인 확인 후 계좌 등록 아래 주소에서 gym-refund-center.net"
    )
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "피아노 무료로 드려요 운송비는 받는 분이 기사님께 직접 드리면 돼요",
        "무료 나눔 받았는데 택배비는 착불로 냈어",
        "감정서 발급비 내면 비싸게 사 준다는 건 사기래",
        "예약 확정 문자 받고 현장에서 결제했어",
        "예약 확정은 아래 링크에서 확인만 하세요 결제는 현장에서",
        "공짜로 드린다면서 배송비 먼저 보내라는 건 사기야",
    ],
)
def test_hobby_gear_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_free_item_shipping_fee_is_flagged_with_advice(client):
    body = check(client, "중고 피아노 무료로 드려요 대신 운송 업체 쪽에 운송비 25만원 먼저 입금하셔야 배차 잡혀요")
    assert body["risk"] != "low"
    assert any("기사님께 직접" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "바이올린 감정 결과 명품으로 나왔어요 감정서 발급비 40만원 입금하시면 고가 매입 연결해 드립니다",
        "[OO낚시] 주말 선상 낚시 예약 확정하려면 아래 링크에서 선결제 부탁드립니다 boat-fishing-pay.top",
    ],
)
def test_hobby_gear_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "전자 드럼 그냥 가져가세요 용달비는 가져가시는 분이 기사님께 내시면 돼요",
        "그냥 가져가라길래 화물비 미리 보내라는 건 사기래",
        "나눔 해요 직접 오셔서 가져가세요",
    ],
)
def test_reworded_free_item_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_take_it_free_but_pay_freight_first_is_flagged(client):
    text = "이사 가서 전자 드럼 그냥 가져가세요 용달 기사님 쪽으로 화물비 15만원만 미리 보내 주시면 내일 실어 보낼게요"
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "납골당 분양권 3배에 사 준다면서 하나 더 사라는 건 사기래",
        "어머니 납골당 옆자리 하나 더 사 두려고 시설에 입금했어",
        "태양광 분양 매월 45만원 수익 보장이라던데 믿을 수 없어",
        "태양광 설치하고 매월 10만원 정도 전기료 아꼈어",
        "귀농 지원금 받게 해 준대서 군청에 직접 물어봤어",
        "보조금 대상자로 선정돼서 자부담금 납부 후 설치했어",
        "농지 지분 10배 무조건 오른다는 말은 사기야",
        "땅 지분 사 두면 10배 오른다던 기획부동산 조심해",
    ],
)
def test_rural_and_memorial_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_memorial_buyback_scam_is_flagged_with_advice(client):
    text = (
        "어르신 갖고 계신 납골당 분양권 저희가 3배 값에 사 드릴게요 대신 묶음 매각이라 "
        "한 기 더 사 두셔야 해서 500만원 입금 부탁드립니다"
    )
    body = check(client, text)
    assert body["risk"] != "low"
    assert any("시설에 직접" in a for a in body["actions"]), body["actions"]


@pytest.mark.parametrize(
    "text",
    [
        "고속도로 IC 들어올 농지 지분 쪼개서 팝니다 평당 10만원인데 개발되면 10배 무조건 오릅니다 오늘 계약하셔야 해요",
        "태양광 발전소 1구좌 분양 3천만원 매월 45만원 수익 20년 보장 한전이 다 사 줍니다",
        "귀농 정착 지원금 3억 받게 해 드립니다 서류 저희가 다 해 드리고 착수금 100만원 먼저 입금하시면 바로 접수",
        "[농기계 지원 사업] 트랙터 보조금 대상자로 선정되셨습니다 행정 수수료 30만원 납부 후 지급되니 "
        "아래 계좌로 입금 바랍니다",
    ],
)
def test_rural_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "봉안당 자리 두 배에 사 준다며 세트로 하나 더 분양받으라는 건 사기래",
        "임야 지분 다섯 배는 그냥 오른다던데 조심해",
        "태양광 분양 다달이 35만원씩 25년 확정이라던데 사기 같아",
        "정착금 저희 통하면 100% 나온다는 업체는 피하래",
        "영농 정착금은 계약금 선지급 없이 군청에서 받았어",
        "태양광 설치하고 다달이 5만원씩 전기료 줄었어",
    ],
)
def test_reworded_rural_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "봉안당 자리 가지고 계시죠 법인에서 두 배 넘게 쳐서 매입하려는데 세트로 넘겨야 해서 "
        "한 자리만 추가 분양받으시면 됩니다 대금 400만원 이체 부탁드려요",
        "신도시 발표 앞둔 임야 공유 지분 소액으로 사 두세요 3년이면 다섯 배는 그냥 오릅니다 손해 볼 일 없어요",
        "영농형 태양광 분양 한 구좌 2천5백만원 넣으시면 다달이 35만원씩 들어오고 25년 확정 수익입니다",
        "청년 창업농 영농 정착금 저희 통하면 100% 나옵니다 사업 계획서 대신 써 드리고 계약금 80만원 선지급 조건입니다",
    ],
)
def test_reworded_rural_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "실수로 더 보냈다며 차액 돌려 달라는 건 사기래",
        "부업 교육 키트 먼저 구매하셔야 한다는 데는 거르래",
        "재택 부업 시작하면서 노트북 장비 세트 내 돈으로 샀어",
        "결제 확인은 아래 링크 말고 은행 앱에서 했어",
        "대금 들어왔는지 은행 앱 로그인해서 확인했어",
        "플랫폼 수수료 아까워도 안에서 계약하는 게 안전해",
    ],
)
def test_freelance_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "번역 의뢰비 30만원 보내야 하는데 실수로 300만원을 보냈네요 차액 270만원 이 계좌로 바로 돌려주실 수 있을까요",
        "데이터 라벨링 재택 부업 하루 2시간 월 150 가능합니다 "
        "시작하려면 작업용 교육 키트 9만9천원 먼저 구매하셔야 해요",
        "디자인 시안 대금 송금했습니다 아래 링크에서 결제 확인하시려면 "
        "이메일 계정으로 로그인하세요 pay-confirm-docs.com",
    ],
)
def test_freelance_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "로고 작업비 입금 확인은 은행 앱 알림으로 봤어",
        "작업비 먼저 달라는 디자이너는 거르래",
        "합격하고 회사 계정 발급받아서 바로 일했어",
        "최종 합격했는데 아이디 생성비 보내 주셔야 한다는 건 사기래",
        "외주 작업비는 납품하고 나서 입금됐어",
        "초과분 거래처 계좌로 돌려보내 달라는 건 사기야",
    ],
)
def test_reworded_freelance_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "문서 입력 재택 업무 최종 합격 아이디 생성비 2만원 보내 주셔야 작업 배정됩니다",
        "지워진 카톡 대화 살려 드립니다 무조건 됩니다 작업비는 착수 전에 미리 보내 주셔야 해요",
    ],
)
def test_reworded_freelance_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "시터 지원자 건강검진은 회사가 비용 내 줬어",
        "합격하고 보증금 맡겨 주셔야 한다는 건 사기래",
        "앱 말고 한 달 치 먼저 보내 달라는 시터는 거르래",
        "헬스장 1년치 선결제하고 홈페이지 www.gym.co.kr 에서 확인했어",
        "방역 1년치는 방문 견적 받고 계약했어",
        "연간 회원권 선결제는 매장에서 카드로 했어",
    ],
)
def test_home_helper_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "베이비시터 최종 합격하셨어요 아이 안전 때문에 신원 보증금 50만원 맡겨 주셔야 근무 시작 가능합니다",
        "시터 지원자분들은 지정 병원 건강검진이 필수예요 아래 링크에서 검진비 6만원 선결제하시면 예약 잡힙니다",
        "바퀴벌레 정기 방역 연간 계약 오늘만 50% 할인 아래 링크에서 1년치 선결제하시면 적용됩니다 pest-care-pay.click",
        "돌봄 앱 수수료가 너무 비싸서요 앱 말고 제 통장으로 직접 한 달 치 먼저 보내 주시면 시간 더 봐 드릴게요",
    ],
)
def test_home_helper_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "이모님 매칭 가입비 미리 넣으라는 데는 거르래",
        "시터 앱 통하면 수수료 떼이지만 그래도 앱으로 2주 치 결제했어",
        "바우처 대신 처리해 준다며 처리비 먼저 달라는 건 사기래",
        "지원 감사 문자 받고 검사는 보건소에서 했어",
        "헬스장 6개월 치 결제하고 영수증 받았어",
        "도우미 등록비는 구청 사업이라 없었어",
    ],
)
def test_reworded_home_helper_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "청소 이모님 연결 플랫폼이에요 대기 없이 바로 배정받으시려면 우선 매칭 가입비 12만원 미리 넣어 주셔야 합니다",
        "아이 돌봄 선생님 지원 감사합니다 저희 협력 병원에서만 검사 인정돼요 "
        "검사비 5만원 아래 주소에서 먼저 결제해 주세요 care-test-booking.com",
        "첫만남 이용권이랑 산모 도우미 지원 저희가 다 대신 처리해 드려요 처리비 15만원 선입금 확인되면 바로 진행합니다",
        "[OO홈케어] 흰개미 예방 소독 6개월 치 오늘 결제하시면 반값 "
        "아래 링크에서 미리 결제 부탁드립니다 home-care-pay.top",
        "시터 앱 통하면 수수료 떼이니까 그냥 저한테 2주 치 미리 쏴 주세요 그럼 시급도 깎아 드릴게요",
    ],
)
def test_reworded_home_helper_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "카풀 정기권 제 계좌로 먼저 보내 달라는 사람은 거르래",
        "카풀 앱 수수료 아까워도 앱으로 한 달 정기권 결제했어",
        "보증금은 아래 링크에서 결제하라는 문자는 사기래",
        "렌터카 보증금은 공식 앱 링크에서 결제했어",
        "대리운전 기사 등록하고 보험은 회사가 들어 줬어",
        "기사 등록 보험료 선납하라는 건 거르래",
    ],
)
def test_leisure_rental_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "출퇴근 카풀 같이 하실래요 앱 수수료 아까우니 한 달 정기권 15만원 "
        "제 계좌로 먼저 보내 주시면 내일부터 태워 드려요",
        "캠핑카 인수 전 파손 보증금 50만원 아래 링크에서 결제해 주셔야 차 키 전달 가능합니다 camp-car-deposit.shop",
        "대리운전 기사 등록 완료됐습니다 첫 콜 받으시려면 보험료 12만원 선납하셔야 배정됩니다",
    ],
)
def test_leisure_rental_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "트레일러 계약금 먼저 넣어 주시는 분으로 확정한다는 건 거르래",
        "환불 처리비 먼저 송금하라는 건 사기래",
        "배낚시 결항이라 환불 처리비 없이 다 돌려받았어",
        "렌트 예치금은 결제가 필요합니다 해서 매장에서 카드로 했어",
        "탁송 기사 가입 승인 나고 보험은 회사가 들어 줬어",
        "먼저 입금해 주시는 분께 판다는 판매자는 피하래",
    ],
)
def test_reworded_leisure_rental_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "차박용 캠핑트레일러 빌려드려요 문의 많아서 계약금 20만원 먼저 넣어 주시는 분으로 확정할게요",
        "배낚시 예약 건 풍랑으로 결항됐어요 예약금 돌려받으시려면 환불 처리비 3만원 먼저 송금 바랍니다",
        "렌트 차량 인도 전에 사고 대비 예치금 40만원 결제가 필요합니다 "
        "아래 주소 눌러서 진행해 주세요 rent-safe-hold.site",
        "탁송 기사님 가입 승인됐어요 운행 시작 전에 단체 보험 가입비 10만원 미리 입금해 주셔야 콜 열립니다",
    ],
)
def test_reworded_leisure_rental_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "명의만 잠깐 빌려주시면 사례금 준다는 건 대포통장이래 하지 마",
        "안마의자 명의 이전은 렌탈사 고객센터에서 했어",
        "미교체 시 정지된다며 링크에서 결제하라는 문자는 사기래",
        "인터넷 요금 미납으로 정지됩니다 해서 공식 앱에서 납부했어",
        "필터 교체비는 기사님 방문 때 카드로 결제했어",
        "렌탈 정지됐다가 앱에서 결제하고 풀렸어",
    ],
)
def test_rental_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[정수기 관리] 고객님 필터 교체 시기 지났습니다 미교체 시 위생 문제로 렌탈이 정지됩니다 "
        "아래 링크에서 교체비 결제해 주세요 water-filter-care.xyz",
        "안마의자 렌탈 명의만 잠깐 빌려주시면 사례금 50만원 드려요 렌탈료는 저희가 다 냅니다",
    ],
)
def test_rental_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "상담사 본인 통장으로 넣어 달라는 건 사기래 조심해",
        "렌탈 계약자로 이름만 올려 주시면 돈 준다는 건 대포래",
        "미납액 넣으시면 취소된다는 문자 받고 공식 앱에서 확인했어",
        "연체료는 공식 앱에서 넣어 주세요라고 안내 왔어",
        "사은품 보증금 송금 부탁한다는 건 사기래",
        "상담사님이 통장 사본 보내 달라고 해서 렌탈사 앱으로 올렸어",
        "가상계좌로 미납액 넣으시면 취소된다는 문자는 사기래",
    ],
)
def test_reworded_rental_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "공기청정기 약정 남은 거 해지비 저희가 다 물어 드립니다 신규 가입 첫 달 선납 25만원만 "
        "상담사 본인 통장으로 넣어 주세요",
        "렌탈 계약자로 이름만 올려 주시면 한 대당 30만원씩 바로 드립니다 월 요금은 회사가 부담해요",
        "건조기 구독료 미납 2회로 법적 조치 들어갑니다 오늘 안에 안내드린 가상계좌로 미납액 넣으시면 취소됩니다",
        "렌탈 옮기시면 현금 35만원 돌려드립니다 지급 전에 사은품 확인 보증금 8만원 송금 부탁드려요",
    ],
)
def test_reworded_rental_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "지갑 주웠다며 택배비 먼저 보내 달라는 건 사기래",
        "강아지 데리고 있다고 사례금 먼저 달라면 조심하래",
        "지갑 주워서 경찰서에 맡겼고 주인이 사례금 보내 줬어",
        "분실 휴대폰은 삼성 계정으로 로그인해서 내 디바이스 찾기 했어",
        "분실 신고하고 카드사 앱에서 재발급 받았어",
        "공항 분실 수하물 찾았습니다 연락 와서 항공사 카운터에서 받았어",
    ],
)
def test_lost_item_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "지갑 주웠는데 신분증 보고 연락드려요 택배로 보내 드릴 테니 택배비 8천원 먼저 이 계좌로 보내 주세요",
        "고객님 분실하신 아이폰이 습득되었습니다 위치 확인하려면 아래 링크에서 애플 계정으로 로그인하세요 "
        "find-my-lost.info",
        "전단지 보고 연락드려요 강아지 저희가 데리고 있어요 사례금 절반 먼저 보내 주시면 사진이랑 위치 보내 드릴게요",
        "공항 분실 수하물 찾았습니다 해외 경유라 통관비 4만원 납부하셔야 배송 출발합니다 계좌 안내드릴게요",
    ],
)
def test_lost_item_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "가방 발견했다며 퀵비 미리 보내 달라는 건 사기래",
        "고양이 우리 집에 있다며 병원비 먼저 달라면 조심하래",
        "분실 캐리어는 항공사가 보관 중이라 관세 없이 받았어",
        "잃어버린 폰은 삼성 계정 비밀번호 입력해서 위치 찾았어",
        "맡겨져 있던 우산 찾으러 가서 2만원어치 커피 샀어",
        "길고양이 우리 집에 있는데 병원비 10만원 들었어",
    ],
)
def test_reworded_lost_item_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "버스에서 가방 발견해서 안에 명함 보고 연락드립니다 퀵으로 보내 드릴게요 퀵비 1만 5천원 미리 입금 부탁드려요",
        "잃어버리신 갤럭시 폰 저희 매장에 맡겨져 있습니다 본인 확인용으로 아래 주소 들어가 "
        "삼성 계정 비밀번호 입력해 주세요 galaxy-lostfound.net",
        "고양이 찾는 글 봤어요 지금 우리 집에 있는데 먹이값이랑 병원비 들었으니 "
        "10만원 먼저 쏴 주시면 바로 데려다 드릴게요",
        "항공사 분실 캐리어 보관 중입니다 국제 반송 건이라 관세 3만 8천원 선결제되어야 "
        "출고됩니다 입금 계좌 문자로 드릴게요",
    ],
)
def test_reworded_lost_item_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "기존 회비 통장은 해지했다고 총무가 단톡방에 공지했어",
        "원래 통장은 해지해서 새 통장 만들었어",
        "곗돈 순번 당겨 준다며 웃돈 먼저 달라는 건 사기래",
        "회비 정산은 아래 링크에서 카카오 계정으로 로그인하라는 건 피싱이래",
        "모임 회비 정산했고 카톡 정산하기로 보냈어",
        "이 계좌로 새로 보내 달라는 연락은 전화로 꼭 확인하래",
    ],
)
def test_club_dues_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "동창회 총무가 이번에 저로 바뀌었어요 기존 회비 통장은 해지했으니 올해 회비 5만원 이 계좌로 새로 보내 주세요",
        "곗돈 순번 앞당겨 드릴 수 있어요 웃돈 30만원만 먼저 주시면 다음 달에 바로 타시게 해 드릴게요",
        "모임 회비 정산 완료됐습니다 본인 몫 확인하려면 아래 링크에서 카카오 계정으로 로그인하세요 club-settle.click",
    ],
)
def test_club_dues_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "예전 통장은 정지돼서 알려 드리는 계좌로 다시 넣어 달라는 건 꼭 전화로 확인하래",
        "먼저 송금하신 순서대로 제작한다는 공구는 거르래",
        "번호계 다음 차례로 끼워 준다며 수고비 미리 달라면 사기래",
        "송금하신 순서대로 배송 출발했어요",
        "알려 드리는 계좌로 다시 넣어 줬고 영수증 받았어",
        "곗돈 다음 차례로 끼워 줘서 고마웠어",
    ],
)
def test_reworded_club_dues_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "향우회 회계 맡게 된 사람입니다 예전 모임 통장은 정지돼서 못 써요 "
        "연회비 3만원 지금 알려 드리는 계좌로 다시 넣어 주세요",
        "볼링 동호회 팀 티셔츠 단체 주문 받아요 선착순 20명 먼저 송금하신 순서대로 제작 들어갑니다 1인 3만 5천원",
        "번호계 다음 차례로 끼워 드릴게요 대신 수고비 20만원 미리 넣어 주셔야 이번 달 곗돈 받으세요",
    ],
)
def test_reworded_club_dues_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "여권 대신 뽑아 준다며 급행비 먼저 달라는 건 사기래",
        "전자여행허가는 아래 공식 사이트 주소에서 결제했어 esta.cbp.dhs.gov",
        "입국 심사 때 수수료 없이 통과했어",
        "사전 등록은 링크에서 무료로 했고 결제는 없었어",
        "비자 대행사에 서류 맡기고 수수료는 카드로 냈어",
        "여권 사진은 사진관에서 만들어 드린다고 해서 찍었어",
    ],
)
def test_travel_document_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "미국 여행 전자여행허가 승인 지연 중입니다 급행 처리 수수료 9만 8천원 아래 사이트에서 결제하시면 "
        "24시간 내 승인됩니다 esta-fast-approve.com",
        "여권 급하게 필요하시죠 구청 안 가도 제가 3일 안에 뽑아 드려요 "
        "급행비 25만원 먼저 입금해 주시면 바로 접수합니다",
        "일본 입국 전 사전 등록 필수입니다 미등록 시 입국 거부될 수 있으니 아래 링크에서 등록비 결제 후 QR 받으세요 "
        "japan-entry-pass.xyz",
    ],
)
def test_travel_document_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "링크 눌러서 휴대폰 인증 진행해 달라는 문자는 사기래",
        "앱 업데이트하고 링크 눌러서 인증 진행했어",
        "비자 받게 해 준다며 처리비 선입금 달라는 건 사기래",
        "정정비 저한테 보내 달라는 여행사는 거르래",
        "eTA 신청비는 공식 사이트에서 카드로 냈어",
        "항공권 변경비 제 카드로 결제했어",
    ],
)
def test_reworded_travel_document_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "캐나다 eTA 심사 보류 상태입니다 우선 심사 신청비 7만 5천원 결제하셔야 출국 전 승인 가능합니다 "
        "링크 확인 eta-priority.site",
        "비자 인터뷰 없이 받게 해 드립니다 대사관 쪽에 아는 사람 있어요 처리비 80만원 선입금 주시면 2주 안에 나옵니다",
        "고객님 해외 로밍 이상 사용 감지 요금 폭탄 방지하려면 링크 눌러서 휴대폰 인증 진행해 주세요 roam-stop.top",
        "예약하신 항공권 생년월일 오류 있어요 수정 안 하면 탑승 못 해요 "
        "정정비 5만원 저한테 보내 주시면 제가 처리해 드립니다",
    ],
)
def test_reworded_travel_document_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "무료 수거라면서 출장비 먼저 달라는 건 사기래",
        "폐가전 무료 수거 기사님이 오셔서 출장비 없이 가져갔어",
        "헌옷 매입합니다 해서 불렀더니 와서 무게 달고 돈 줬어",
        "과태료 부과 예정이라 아래 정부24 링크에서 확인했어",
        "보조금 대행해 드린다며 대행비 먼저 달라면 거르래",
        "금니 비싸게 매입한다고 해서 가게 가서 팔았어",
    ],
)
def test_pickup_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "폐가전 무료 수거해 드려요 다만 기사님 출장비 2만원은 예약 확정용으로 먼저 계좌로 보내 주셔야 방문합니다",
        "조기폐차 보상금 최대 300만원 대상 차량입니다 저희가 말소 대행해 드리니 "
        "대행비 15만원 선입금하시면 보상금까지 받아 드려요",
        "헌옷 kg당 2천원 최고가 매입합니다 수거 차량 배정비 1만원 미리 이체해 주시면 오늘 바로 갑니다",
        "[구청 대형폐기물] 신고 미완료 상태입니다 무단투기 과태료 방지를 위해 아래 링크에서 스티커 비용 결제해 주세요 "
        "bulky-waste-pay.site",
        "금니 은수저 시세보다 30% 더 쳐 드려요 감정 키트 받으시려면 키트비 3만원 먼저 입금해 주세요",
    ],
)
def test_pickup_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "공짜로 가져가 준다면서 유류비 선불로 달라는 건 사기래",
        "고철 2배로 사 준다며 배차비 먼저 달라면 거르래",
        "고물상 아저씨가 비싸게 사 드린다고 해서 갖다 팔았어",
        "무료로 가져가 드려요 하고 와서 가져가셨어 유류비는 안 받았어",
        "짐 처분합니다 공지 받고 업체 앱에서 결제했어",
        "폐휴대폰 비싸게 사 드린다길래 매장 가서 팔았어",
    ],
)
def test_reworded_pickup_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "안 쓰는 냉장고 세탁기 공짜로 가져가 드립니다 대신 차량 유류비 3만원 선불로 받고 있어요 계좌 드릴게요",
        "폐지 고철 시세 2배로 사 드려요 트럭 보내 드리려면 기사 배차비 1만 5천원 먼저 송금 부탁해요",
        "폐휴대폰 금 추출해서 비싸게 사 드립니다 택배 봉투 보내 드리려면 봉투값 2만원 미리 넣어 주세요",
        "보관 이삿짐 연체 3개월째입니다 이번 주 안에 안 내시면 짐 처분합니다 "
        "링크로 바로 결제 부탁드려요 move-box-store.top",
    ],
)
def test_reworded_pickup_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "링크에서 본인 인증하시면 반환된다는 문자는 사기래",
        "따릉이 앱에서 본인 인증하시면 반환된다고 해서 앱에서 했어",
        "KTX 표 먼저 입금하면 보내 준다는 양도는 거르래",
        "교통카드 잔액 환불은 수수료 500원 내고 편의점에서 받았어",
        "고속버스 취소는 앱에서 카드 취소로 환불됐어",
        "미납 통행료는 도로공사 홈페이지에서 냈어",
    ],
)
def test_transit_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_bike_deposit_link_auth_is_flagged(client):
    text = (
        "공공자전거 보증금 반환 안내 미반환 보증금 있으니 링크에서 휴대폰 본인 인증하시면 반환됩니다 bike-deposit.info"
    )
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "미납 통행료 결제는 여기서 하라는 문자 받았는데 사기래",
        "주차료 미납분 결제는 여기서 하시면 돼요 하고 관리실 창구 알려줬어",
        "마일리지 소멸 전에 항공사 앱에서 로그인해서 썼어",
        "포인트 소멸 예정이라 현금으로 바꾸려고 카드사 앱 들어갔어",
        "카드 번호랑 유효기간 문자로 달라는 건 사기래 조심해",
        "카드 번호랑 유효기간 바뀌어서 앱에 새로 등록했어",
    ],
)
def test_reworded_transit_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "고속도로 통행료 미결제 차량으로 확인됐습니다 오늘까지 안 내시면 체납 처분 들어가요 "
        "결제는 여기서 toll-unpaid.site",
        "알뜰교통 마일리지 적립금 소멸 예정 안내 소멸 전에 아래 주소 접속해서 은행 계정 로그인하시면 "
        "현금으로 받으실 수 있어요 mileage-cash.top",
        "예매하신 시외버스 운행 취소로 전액 환불됩니다 환불 받을 카드 번호랑 유효기간 이 번호로 문자 주세요",
    ],
)
def test_reworded_transit_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "상조 해약하면 환급금 돌려받게 해 준다며 대행비 먼저 달라는 건 사기래",
        "상조 해약 환급금 돌려받게 해 드린다고 고객센터에서 안내해 줬어 수수료는 없대",
        "당첨됐다고 배송비 결제해 주세요 하는 문자는 거르래",
        "경품 당첨돼서 배송비는 내가 앱에서 결제해 주세요 해서 냈어",
        "추모 앨범 사진관에서 만들고 배송비 따로 냈어",
        "조의금 계좌는 상주한테 직접 물어봤어",
    ],
)
def test_funeral_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "고인 추모 영상 앨범 무료 제작 이벤트 당첨 배송비 3,900원만 아래 링크에서 결제해 주세요 memorial-album.shop",
        "가입하신 상조 해약하시면 환급금 400만원 돌려받게 해 드려요 대행비 15만원 먼저 보내 주시면 바로 진행합니다",
    ],
)
def test_funeral_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "안내드리는 계좌로 송금 바랍니다 하는 문자는 은행 앱에서 확인해 보래",
        "관리비는 안내드리는 계좌로 입금해 주세요 라고 관리사무소 공지 붙었어",
        "지원금 접수비 미리 넣어 주면 대신 신청해 준다는 건 사기래",
        "무료 증정 대상이라고 택배비만 결제하라는 문자는 거르래",
        "상조 납입금 돌려받으실 수 있게 해 드린다고 고객센터에서 안내했어",
        "이장 지원금은 군청에서 대신 신청해 드린다고 했어 비용은 없대",
    ],
)
def test_reworded_funeral_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO추모공원] 유족 측 요청으로 부의금 계좌가 변경됐습니다 이전 계좌로 보내지 마시고 "
        "안내드리는 계좌로 송금 바랍니다",
        "조상 묘가 도로 공사 부지에 포함돼 이장비 지원금 600만원 받으실 수 있어요 "
        "접수비 20만원 미리 넣어 주시면 대신 신청해 드립니다",
        "추모 액자 무료 증정 대상자로 뽑히셨습니다 택배비 4천원만 링크에서 결제하시면 보내 드려요 memorial-frame.store",
        "상조 가입하신 거 해지하시면 납입금 전액 돌려받으실 수 있게 해 드려요 처리비 10만원 선입금 부탁드립니다",
    ],
)
def test_reworded_funeral_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "링크에서 카드 번호 입력하라는 문자는 사기래 www.police.go.kr 에서 확인해",
        "쿠팡 앱 결제 화면에서 카드 번호 입력하고 샀어",
        "에너지바우처는 아래 링크에서 카드 번호 입력하시면 된다는 문자 받고 주민센터 갔어",
        "사이트에서 카드 정보 등록하세요 라는 안내는 공식 앱에서만 하래",
        "태양광 패널 설치 계약금은 업체 방문 후 카드로 냈어",
        "보일러 교체 지원금 자부담금은 설치 끝나고 냈어",
    ],
)
def test_energy_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_energy_voucher_card_link_is_flagged(client):
    text = (
        "에너지바우처 겨울 난방비 30만원 지원 대상입니다 아래 링크에서 카드 번호 입력하시면 바로 충전됩니다 "
        "energy-voucher.kr.co-help.site"
    )
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "매달 50만원 나오고 원금 보장이라는 투자는 사기래",
        "예금은 매달 이자 나오고 원금 보장돼서 은행에 넣었어",
        "카드 번호를 아래 사이트에 등록해 주세요 라는 문자는 거르래",
        "무료 체험인데 배송비 먼저 결제하라는 건 조심하래",
        "무료 발급 카드라 수수료 먼저 낼 필요 없다고 은행에서 그랬어",
        "주소 들어가셔서 인증 마치시면 된다는 문자는 사기래 kepco.co.kr에서 확인해",
        "보일러 설치 끝나고 본인 부담금 입금 확인돼야 영수증 준대",
        "전기차 지원금 대행료는 대리점에서 안 받는대",
    ],
)
def test_reworded_energy_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "햇빛 발전 지분 투자 한 구좌만 남았어요 매달 120만원 꼬박꼬박 들어오고 "
        "원금 보장됩니다 지금 송금하시면 바로 등록해 드려요",
        "난방비 지원 30만원 대상 가구로 확인됐습니다 지원금 받을 카드 "
        "번호를 아래 사이트에 등록해 주세요 heat-support.co-kr.site",
        "전기차 충전 멤버십 카드 공짜로 드려요 다만 카드 제작비 6천원은 미리 이체해 주셔야 발송됩니다",
        "한전 요금 할인 대상자 안내 주소 들어가셔서 휴대폰 인증 마치시면 다음 달부터 할인됩니다 kepco-sale.click",
        "오래된 보일러 무상 교체 사업 선정되셨습니다 본인 부담금 15만원 우선 입금 확인돼야 설치 일정 잡아 드려요",
        "전기차 지원금 신청 대행합니다 예산 소진 전에 넣으려면 대행료 25만원 먼저 보내 주세요",
    ],
)
def test_reworded_energy_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "암 수치 떨어진다며 오늘 입금하라는 건강식품은 사기래",
        "항암 치료 받고 암 수치 떨어졌어 병원비는 카드로 냈어",
        "혈압 약 먹고 혈압 떨어져서 약국에 처방전 냈어",
        "미청구 실손보험금은 보험사 앱에서 인증 후 바로 수령했어",
        "링크에서 인증 후 바로 수령하라는 문자는 거르래",
        "당뇨 수치 좋아진다는 영양제 광고는 믿지 마",
    ],
)
def test_health_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "이 약초 즙 드시면 암 수치 확 떨어집니다 "
        "이번 달 물량 한정이라 오늘 입금해 주셔야 보내 드려요 원래 50만원인데 30만원",
        "[보험금 안내] 미청구 실손보험금 47만원 확인 아래 링크에서 "
        "휴대폰 본인 인증 후 바로 수령하세요 insure-claim.top",
    ],
)
def test_health_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "당뇨가 싹 잡힌다며 지금 송금하신 분만 준다는 건 사기래",
        "운동하고 식단 바꿨더니 당뇨가 잡혔어 병원비는 카드로 냈어",
        "주소 들어가서 주민등록번호랑 통장 번호 적어 달라는 문자는 거르래",
        "정부24 사이트에서 주민등록번호랑 계좌 번호 입력해서 지원금 신청했어",
        "본사 말고 개인 통장으로 보내 달라는 건 사기래",
        "무료 체험 끝나고 보증금은 카드 취소로 돌려받았어",
        "받지 못한 의료비는 보험사 앱에서 청구했어",
        "링크 눌러 인증만 하시면 된다는 문자는 조심하래",
    ],
)
def test_reworded_health_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "이 버섯 진액 한 달만 드시면 당뇨가 싹 잡힙니다 재고 몇 박스 안 남아서 지금 송금하신 분만 챙겨 드려요",
        "노인 보청기 무상 지원 대상 안내 아래 주소 들어가셔서 "
        "본인 확인용 주민등록번호와 통장 번호 적어 주세요 ear-gov-help.site",
        "마사지기 무료 체험 당첨되셨어요 기기 파손 대비 보증금 15만원 미리 넣어 주시면 2주 뒤 전액 환불돼요",
        "[실손 청구 안내] 받지 못한 의료비 32만원 있습니다 링크 눌러 "
        "휴대폰 인증만 하시면 바로 입금돼요 claim-back.click",
        "혈압계 렌탈 중도 해지 위약금 12만원 나왔습니다 본사 말고 제 개인 통장으로 보내 주셔야 바로 처리돼요",
    ],
)
def test_reworded_health_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "깜짝 생일 파티라 다른 친구들한테는 비밀로 해 줘 회비는 내 개인 계좌로 보내",
        "교단에는 알리지 말라며 개인 계좌로 헌금 보내라는 건 사기래",
        "후원은 아래 링크에서 결제하라는 문자는 거르래 www.chest.or.kr 에서 해",
        "사랑의열매 홈페이지에서 후원 결제했어",
        "성지순례 예약금은 여행사 법인 계좌로 냈어",
        "선교사님 귀국하셔서 교회에서 보고회 했어",
    ],
)
def test_faith_community_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "성도님 교회 새 성전 건축 헌금 이번 주까지 목사님 개인 계좌로 보내 주시면 "
        "명단에 올려 드립니다 다른 성도님들께는 비밀로 해 주세요",
        "아프리카 선교지에서 긴급 상황입니다 선교사님이 억류돼서 "
        "오늘 안에 500만원 보내 주셔야 풀려나요 교단에는 아직 알리지 말아 주세요",
        "[사랑나눔봉사단] 독거노인 겨울 이불 후원 1구좌 3만원 "
        "아래 링크에서 바로 결제 부탁드립니다 love-share.donate-now.site",
    ],
)
def test_faith_community_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "목사님 본인 통장으로 헌금 보내라는 문자는 사기래",
        "헌금은 교회 공식 계좌로 보내고 목사님 본인 통장은 쓰지 않는대",
        "흉한 기운 있다며 천도재 비용 달라는 건 거르래",
        "꿈자리가 흉한 기운이라 절에 가서 기도하고 왔어",
        "원장님 본인 계좌로 입금하라던데 학원 법인 계좌가 맞는지 확인해 봐",
        "동대표가 놀이터 보수 비용 관리비로 나온다고 공지했어",
    ],
)
def test_reworded_faith_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "집사님 본당 리모델링 특별 헌금 담임목사님 본인 통장으로 금요일까지 부탁드려요 "
        "다른 교인들께는 비밀로 해 주세요",
        "해외 의료 선교팀이 현지에서 체포됐어요 보석금 300만원 "
        "오늘 중으로 송금 부탁드립니다 본부에는 아직 말하지 말아 주세요",
        "[희망나눔회] 결식아동 도시락 후원 한 달 2만원 아래 주소로 바로 후원 부탁드립니다 hope-meal.give-now.site",
        "보살님께서 가족에게 흉한 기운이 있다고 하셨어요 천도재 비용 99만원 계좌로 보내 주시면 바로 올려 드려요",
    ],
)
def test_reworded_faith_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "보증금은 기프트카드로만 받는다는 호텔은 사기래",
        "편의점에서 구글플레이 기프트카드 사서 게임 결제했어",
        "문화상품권으로만 결제 가능한 이벤트라 상품권 샀어",
        "노쇼 위약금은 펜션 사장님 계좌로 보냈어 미리 안내받은 거야",
        "위약금 개인 계좌로 안 보내면 신고한다는 문자는 거르래",
        "숙소 취소 위약금은 예약 앱에서 처리됐어",
    ],
)
def test_lodging_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "지난번 예약하시고 안 오셔서 위약금 15만원 발생했습니다 사장 개인 계좌로 오늘까지 넣어 주셔야 신고 안 합니다",
        "해외 호텔 예약 보증금은 구글플레이 기프트카드 20만원으로만 받습니다 카드 번호 사진 찍어서 보내 주세요",
    ],
)
def test_lodging_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "예약 유지 위해 결제 수단 확인이 필요하다는 문자 받고 호텔 공식 앱에서 확인했어",
        "송금 먼저 해 달라는 펜션은 사기래",
        "이 매물 보시는 분이 많아서 주말에 집 보러 오세요",
        "앱 결제는 수수료 비싸다며 저한테 바로 이체하라는 숙소는 거르래",
        "명의 이전 비용은 거래소 통해서 냈어",
        "숙소 디파짓은 체크인할 때 카드로 걸었어",
        "콘서트 굿즈 보시는 분들이 많네요 공식몰에서 사세요",
    ],
)
def test_reworded_lodging_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO리조트] 예약 유지를 위해 결제 수단 확인이 필요합니다 "
        "오늘 자정까지 확인 안 하시면 예약이 취소됩니다 resort-verify.stay-check.site",
        "바다 앞 풀빌라 연휴 특가 딱 한 자리 남았어요 송금 먼저 해 주셔야 자리 잡아 드리고 지금 보시는 분 많습니다",
        "야놀자 보고 문의하신 거 맞죠 앱 결제는 수수료가 비싸서요 저한테 바로 이체해 주시면 3만원 깎아 드릴게요",
        "콘도 회원권 급하게 넘겨요 시세 절반이고 명의 이전 비용 40만원만 미리 이체해 주시면 바로 서류 진행합니다",
        "해외 숙소 디파짓은 문화상품권 핀번호로만 결제 가능합니다 15만원어치 사서 번호 보내 주세요",
    ],
)
def test_reworded_lodging_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "원래 5만원인데 무료라서 체험 수업 신청했어 돈은 안 냈어",
        "실장님 개인 계좌로 예약금 보내라는 병원은 거르래",
        "미용실 실장님이 카드 결제 해 주셨어",
        "월 300 보장한다며 등록비 먼저 넣으라는 건 사기래",
        "방문판매 등록비는 회사 공식 계좌로 카드 결제했어",
        "정가 3만원이지만 무료 시식이라 먹어 봤어",
    ],
)
def test_beauty_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "피부과 레이저 시술 체험단 선정되셨어요 원래 80만원인데 무료고 "
        "예약금 10만원만 먼저 입금해 주시면 날짜 잡아 드려요",
        "화장품 방문판매 사업자 되시면 월 300 보장 사업자 등록비 50만원만 먼저 넣어 주시면 교육 들어갑니다",
        "성형 견적 상담 예약하시려면 예약금 20만원 실장님 개인 계좌로 먼저 보내 주셔야 원장님 상담 잡힙니다",
    ],
)
def test_beauty_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "정상가 3만원짜리 공짜로 받았어 시식 이벤트라 돈 안 냈어",
        "면세가보다 싸게 판다는 무통장 판매자는 사기래",
        "면세가보다 백화점가가 더 비싸서 면세점에서 샀어",
        "예약비 미리 보내 달라는 피부과는 거르래",
        "미용실 예약비 1만원은 네이버 예약으로 냈어",
        "상담 실장 개인 통장으로 미리 입금하라는 병원은 조심해",
        "재고 몇 개 안 남았대서 공식몰에서 카드로 바로 샀어",
        "매장에 재고 얼마 안 남았다고 해서 내일 가 보려고",
        "시세보다 싸게 판다며 무통장 입금만 가능하다는 판매자는 거르래",
        "정가보다 조금 싸게 샀고 그 가게는 계좌이체만 돼서 가게에서 바로 이체했어",
    ],
)
def test_reworded_beauty_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "보톡스 모델로 뽑히셨어요 정상가 60만원짜리 공짜로 해 드리고 노쇼 방지 예약비 5만원만 미리 보내 주세요",
        "디올 쿠션 정품 면세가보다 싸게 넘겨요 카드 결제는 안 되고 무통장 입금만 가능해요 재고 몇 개 안 남았어요",
        "네일샵 정기권 50만원 결제하시면 두 배로 충전해 드려요 이번 달만 현금 일시불로 받아요",
        "뷰티 디바이스 판매원 모집 매달 250 확정 수익 가입비 40만원 먼저 입금하시면 바로 시작하세요",
        "[OO뷰티] 창립 기념 경품 당첨 스킨케어 세트 무료 택배비 2,500원 아래 링크 결제해 주세요 obeauty-event.top",
        "눈 성형 상담 잡으시려면 상담 실장 개인 통장으로 예약비 15만원 미리 입금해 주셔야 해요",
    ],
)
def test_reworded_beauty_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "시험 문제 유출됐다며 자료비 먼저 보내라는 건 사기래",
        "합격 보장한다는 학원은 수강료 환불 규정부터 보래",
        "이 학원 합격 보장반 수강료는 카드 할부로 냈어",
        "토익 대신 봐 준다는 글은 불법이라 신고했어",
        "시험 없이 자격증 준다면서 수수료 달라는 곳은 거르래",
        "시험 비용은 회사에서 지원해 줬어",
        "기출 문제 풀이 강의 비용은 인강 사이트에서 결제했어",
    ],
)
def test_exam_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO자격시험] 응시료가 두 번 결제되어 환불 대상입니다 "
        "아래 링크에서 계좌 정보 입력 후 환불받으세요 exam-refund.help-desk.click",
        "이번 회차 실기 문제 미리 구했어요 합격 100% 보장이고 자료비 30만원 먼저 보내 주시면 바로 파일 드립니다",
        "[OO인력공단] 합격하신 자격증 발급 수수료가 미납되어 발급이 보류됐습니다 오늘 안에 납부 바랍니다 qnet-pay.info",
        "토익 대신 봐 드립니다 900점 이상 보장 착수금 50만원 입금하시면 신분증 사진만 보내 주세요",
        "[시험센터] 수험표 재발급을 위해 본인 인증이 필요합니다 "
        "인증 안 하시면 응시가 제한됩니다 test-ticket.kr-auth.com",
        "시험 없이 국가 자격증 바로 취득 가능합니다 서류 대행 수수료 70만원만 내시면 한 달 안에 나와요",
    ],
)
def test_exam_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "접수비 중복 납부돼서 고객센터에서 환불받았어",
        "시험지 입수했다며 돈 받는 사람은 사기래",
        "무조건 붙게 해 준다는 학원 광고는 거르래",
        "신원 확인이 필요하다고 해서 은행 창구에 신분증 들고 갔어",
        "발급 수수료가 납부되지 않았다는 문자 받고 공단 앱에서 확인했어",
        "공부 안 해도 자격증 받게 해 준다는 글은 불법이래",
        "대신 응시해 드린다는 광고는 신고했어",
    ],
)
def test_reworded_exam_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO어학시험] 접수비 중복 납부 확인 반환 신청은 아래 주소에서 "
        "은행명과 계좌번호 적어 주세요 lang-test.refund-center.top",
        "이번 필기 시험지 입수했습니다 무조건 붙게 해 드려요 정보비 20만원 선입금하시면 카톡으로 보내 드려요",
        "[OO산업인력공단] 자격증 교부 비용이 납부되지 않아 교부가 중단되었습니다 금일 중 결제하세요 hrd-fee.co",
        "오픽 IH 이상 원하시면 제가 본인 대신 응시해 드려요 선금 40만원 보내 주시고 주민등록증 앞면 찍어 주세요",
        "[시험관리센터] 응시표 출력 오류로 신원 확인이 필요합니다 "
        "확인하지 않으면 시험장 입실이 불가합니다 exam-id.kr-check.net",
        "공부 안 해도 공인 자격증 받게 해 드립니다 절차 진행비 60만원만 입금하시면 서류로 다 처리돼요",
    ],
)
def test_reworded_exam_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "미납 주차요금 4,800원이 있습니다라는 문자 받고 주차장 앱에서 확인했어",
        "아파트 관리비 납부하지 않으면 연체료 붙는다고 공지 붙었네",
        "무료로 달아 준다며 설치 보증금 먼저 이체하라는 건 사기래",
        "개인 계좌로 보내라며 관리사무소 통하면 늦다는 사람은 거르래",
        "총무 개인 계좌로 회비 보냈어 회사로 하면 복잡해서",
        "충전기 설치 보증금은 관리사무소에 냈어",
    ],
)
def test_parking_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO차지] 고객님 충전 회원카드가 결제 실패로 사용 정지되었습니다 "
        "오늘 안에 카드 정보 다시 등록해 주세요 ev-charge.member-card.site",
        "이번에 주차 스티커 새로 발급하는데 발급비 2만원 제 개인 계좌로 보내 주세요 관리사무소 통하면 일주일 걸려요",
        "[공영주차장] 미납 주차요금 4,800원이 있습니다 납부하지 않으면 가산금이 붙습니다 parking-pay.go-kr.top",
        "회사 앞 월 주차권 남은 석 달 반값에 넘깁니다 입금 먼저 해 주시면 주차권 번호 문자로 드려요",
        "전기차 보조금 대신 신청해 드려요 탈락 걱정 없고 대행 수수료 30만원 먼저 보내 주시면 서류 바로 넣습니다",
        "아파트 전기차 충전기 무료로 달아 드립니다 설치 보증금 50만원만 먼저 이체해 주시면 공사 일정 잡아요",
    ],
)
def test_parking_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "카드 승인이 거절돼서 다른 카드로 결제했어",
        "저한테 직접 입금하라며 사무실로 신청하면 늦다는 사람은 사기래",
        "공짜로 설치해 준다며 공사 보증금 먼저 넣으라는 건 거르래",
        "작아진 아기 옷 싸게 양도해요 직거래만 해요",
        "남은 헬스 이용권 싸게 넘겨요 센터에서 명의 변경해요",
        "정기 주차권 싸게 양도한다며 돈 먼저 보내라는 글은 사기래",
    ],
)
def test_reworded_parking_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO충전소] 등록하신 충전 카드 승인이 거절되어 이용이 막혔습니다 "
        "지금 바로 결제 수단 갱신해 주세요 evcard-renew.site",
        "주차 등록증 재발급 비용 만오천원 저한테 직접 입금해 주세요 사무실로 신청하시면 한참 걸려요",
        "[시설관리공단] 주차 요금 미납 건이 확인되었습니다 기한 내 미납 시 가산세 부과됩니다 sisul-pay.click",
        "역 앞 정기 주차권 석 달 치 싸게 양도해요 돈 먼저 보내 주시면 등록 번호 알려 드릴게요",
        "전기차 보조금 서류 대행 해 드려요 무조건 선정되게 해 드리고 수수료 25만원 선입금입니다",
        "완속 충전기 공짜로 설치해 드려요 공사 보증금 40만원만 먼저 넣어 주시면 바로 기사님 보내 드립니다",
    ],
)
def test_reworded_parking_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "원장님 개인 계좌로 예약금 보내라는 조리원은 사기래",
        "학원 원장님이 카드 결제 해 주셨어",
        "팀장님 개인 계좌로 회식비 보냈어 다음 달에 법인카드로 정산해 준대",
        "산후조리원 대기 많아서 예약금은 공식 계좌로 넣었어",
        "돌잔치 홀 마지막 자리래서 직접 가서 계약했어",
    ],
)
def test_childcare_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "산후조리원 취소 자리 하나 났어요 대기 많아서 오늘 예약금 100만원 넣으시는 분께 드려요 "
        "원장님 개인 계좌로 보내 주세요",
        "[보건복지부] 첫만남 이용권 출산 지원금 추가 지급 대상입니다 아래 링크에서 신청하세요 baby-support.go-kr.info",
        "부가부 유모차 새 상품 반값에 드려요 입금 먼저 해 주시면 택배로 바로 보내 드려요 다른 분도 문의 중이에요",
        "아기 성장 사진 무료로 찍어 드려요 대신 앨범 제작비 30만원은 촬영 전에 미리 입금해 주셔야 해요",
        "돌잔치 홀 이번 달 마지막 자리예요 오늘 계약금 50만원 안 넣으시면 다른 분께 넘어가요 계좌 보내 드릴게요",
        "[OO베이비] 육아용품 체험단 당첨 축하드려요 배송비 3,000원만 결제하시면 보내 드려요 obaby-trial.shop",
    ],
)
def test_childcare_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "경품 당첨됐는데 택배비 2,500원만 내시면 된대서 공식 앱 들어가 보니 가짜래",
        "이벤트 당첨돼서 택배비는 내가 냈어",
        "만삭 촬영 공짜인데 앨범 비용은 나중에 원하면 따로 결제하래",
        "경품 당첨됐는데 세금은 회사에서 내 준대",
        "무료 촬영이라더니 앨범 비용 먼저 보내라는 곳은 거르래",
    ],
)
def test_reworded_childcare_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "조리원 2주 자리 급하게 비었어요 먼저 입금하시는 산모님께 드리고 예약금은 대표님 개인 통장으로 받아요",
        "[복지로] 출산 축하금 미수령 내역이 있습니다 기한 내 신청하지 않으면 소멸됩니다 bokjiro-gift.kr-apply.top",
        "스토케 유모차 미개봉 절반 가격에 넘겨요 송금 먼저 해 주셔야 발송하고 찜하신 분 많아요",
        "신생아 만삭 촬영 공짜로 해 드려요 액자랑 앨범 비용 25만원만 촬영 전에 먼저 보내 주세요",
        "백일상 대여 이번 주 마지막 남은 날짜예요 지금 예약금 안 보내시면 바로 다른 분께 드려요 계좌 알려 드릴게요",
        "[OO키즈] 이유식 체험 이벤트 당첨 택배비 2,500원만 내시면 무료로 보내 드립니다 okids-event.top",
    ],
)
def test_reworded_childcare_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "도메인 만료되어 삭제됐다는 메일 받고 등록 업체 사이트에서 확인했어",
        "메일함 용량 초과되어 메일이 안 와서 정리했어",
        "상위 노출 보장한다며 관리비 먼저 넣으라는 업체는 사기래",
        "매출 보장은 없고 광고비는 쓴 만큼 카드로 나간대",
        "홈페이지 무료 제작이라는데 호스팅비는 매달 카드로 낸대",
        "저장 공간 초과되어 사진 백업이 멈췄네 설정에서 정리했어",
    ],
)
def test_web_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[도메인 관리] 고객님의 도메인이 3일 후 만료되어 삭제됩니다 "
        "지금 갱신하지 않으면 홈페이지가 중단됩니다 domain-renew.help-center.top",
        "[iCloud] 저장 공간 결제가 실패하여 사진과 파일이 곧 삭제됩니다 "
        "결제 정보를 업데이트하세요 icloud-storage.billing-fix.com",
        "가게 홈페이지 무료로 만들어 드려요 대신 1년 호스팅비 66만원은 제작 전에 먼저 입금해 주셔야 합니다",
        "지도 검색 1페이지 상위 노출 100% 보장합니다 한 달 관리비 50만원 선입금하시면 바로 작업 들어가요",
        "[메일 관리자] 메일함 용량이 초과되어 새 메일을 받을 수 없습니다 "
        "아래에서 로그인하여 용량을 늘리세요 mail-quota.webadmin.click",
        "쇼핑몰 리뷰 100개 달아 드려요 매출 두 배 보장이고 작업비 절반 30만원 먼저 넣어 주시면 시작합니다",
    ],
)
def test_web_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "사이트 주소 사용 기간 끝나서 접속 차단됐대 호스팅 업체 사이트 들어가서 연장했어",
        "드라이브 용량 요금 미결제라 파일 지워질 수 있대서 앱에서 카드 바꿨어",
        "손님 늘어나는 거 보장한다며 선금 넣으라는 업체는 사기래",
        "무료 체험 끝나면 이용료는 매달 카드로 빠져나간대",
        "이 학원은 성적 향상 보장은 안 하고 수강료는 카드로 내",
        "받은편지함 가득 차서 수신이 중지됐길래 메일 정리했어",
    ],
)
def test_reworded_web_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[호스팅 센터] 사이트 주소 사용 기간이 곧 끝나 접속이 차단됩니다 "
        "연장 결제는 여기서 하세요 host-extend.service-desk.click",
        "[Google] 드라이브 용량 요금이 미결제되어 백업 파일이 지워질 예정입니다 "
        "결제 수단을 바꿔 주세요 gdrive-billing.account-fix.top",
        "쇼핑몰 사이트 공짜로 제작해 드립니다 서버 이용료 1년 치 55만원만 작업 시작 전에 미리 보내 주세요",
        "블로그 검색 첫 화면 노출 무조건 보장해 드려요 월 관리 비용 40만원 먼저 입금해 주시면 오늘 바로 시작해요",
        "[웹메일] 받은편지함이 가득 차 수신이 중지되었습니다 "
        "계정 확인 후 공간을 늘리세요 webmail-space.admin-check.site",
        "플레이스 후기 50건 올려 드려요 손님 세 배 늘어나는 거 보장하고 선금 20만원 넣으시면 바로 작업합니다",
    ],
)
def test_reworded_web_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "무대에 설 수 있게 해 준다며 참가비 송금하라는 건 사기래",
        "무료 점검받았는데 부품비는 수리 끝나고 카드로 냈어",
        "방송에 나가게 해 준다며 출연비 달라는 곳은 거르래",
        "학교 축제 무대에 서려면 참가비 만원 학생회에 내야 해",
        "무료로 점검해 주고 부품비 선입금하라는 곳은 조심해",
    ],
)
def test_music_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "야마하 전자 피아노 거의 새 거 반값에 드려요 먼저 입금해 주시면 바로 택배 보내 드려요 보러 오시는 분 많아요",
        "기획사 오디션 서류 합격하셨어요 최종 합격 보장해 드리고 프로필 촬영비 45만원만 먼저 보내 주시면 일정 잡아요",
        "보컬 레슨 이번 달 등록하시면 할인돼요 등록비는 원장님 개인 계좌로 보내 주셔야 해요",
        "기타 무료로 점검해 드렸는데 부품 교체가 꼭 필요해요 부품비 12만원 선입금하시면 바로 수리 들어가요",
        "다음 달 홍대 공연 무대에 서실 수 있게 해 드려요 출연 참가비 20만원 오늘 안에 송금해 주시면 확정이에요",
        "음원 내시면 매달 수익 100만원 보장해요 유통 등록비 35만원만 먼저 입금하시면 바로 발매해 드려요",
    ],
)
def test_music_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "데뷔까지 책임진다며 사진 비용 먼저 입금하라는 회사는 사기래",
        "출연 확정됐고 참가 비용은 없대 무료 공연이야",
        "매달 수익 보장한다며 등록 비용 선입금하라는 건 거르래",
        "학교 밴드부 공연 출연 확정돼서 참가 비용 만원 동아리 통장에 넣었어",
        "적금은 매달 수익 보장이 아니라 이자만 붙어",
    ],
)
def test_reworded_music_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "롤랜드 디지털 피아노 미개봉 절반 가격이에요 돈 먼저 보내 주시면 오늘 발송하고 문의 엄청 와요",
        "엔터 회사 1차 합격 축하드려요 데뷔까지 책임지고 프로필 사진 비용 40만원만 먼저 입금해 주세요",
        "드럼 레슨 등록비는 학원 말고 원장 개인 통장으로 넣어 주시면 한 달 무료로 더 해 드려요",
        "바이올린 무료 진단 결과 줄받침 교체가 필요해요 교체비 8만원 먼저 송금하시면 바로 고쳐 드립니다",
        "연말 버스킹 무대 출연 확정해 드릴게요 출연료 대신 참가 비용 15만원 오늘 중으로 이체해 주세요",
        "노래 녹음해서 올리시면 매달 수익 보장해 드려요 음원 등록 비용 30만원 선입금하시면 바로 진행합니다",
    ],
)
def test_reworded_music_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "착불 말고 제 계좌로 먼저 보내라는 퀵 기사는 사기래",
        "퀵 운임은 착불 대신 제 계좌로 먼저 보내 드렸어 사장님이 단골이라",
        "배상금 안 보내면 고소한다며 제 계좌로 보내라는 문자는 거르래",
        "대리기사 등록하시려면 보험 가입비는 회사가 내 준대",
        "배달 기사 등록하려면 보증금 넣으셔야 된다는 건 조심해",
    ],
)
def test_ride_courier_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO대리] 지난 이용 요금 결제가 실패했습니다 미결제 시 서비스 이용이 제한됩니다 "
        "아래에서 결제해 주세요 odaeri-pay.site",
        "퀵 기사입니다 물건 실었는데 운임은 착불 말고 지금 제 계좌로 먼저 보내 주셔야 출발할 수 있어요",
        "택시에 지갑 두고 내리셨죠 보관하고 있어요 보관료랑 배송비 3만원 먼저 입금하시면 집으로 보내 드려요",
        "대리기사 등록하시려면 보험 가입비 15만원 먼저 넣으셔야 콜 받으실 수 있어요 제가 대신 처리해 드릴게요",
        "카풀 앱 수수료 아깝잖아요 앱 말고 저한테 한 달 치 미리 보내 주시면 매일 태워 드릴게요",
        "보내신 퀵 물건이 파손됐어요 배상금 20만원 오늘까지 안 보내시면 고소 들어갑니다 제 계좌로 보내세요",
    ],
)
def test_ride_courier_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "도착 후 말고 지금 저한테 송금해 달라는 용달 기사는 사기래",
        "이사 업체는 도착 후 말고 계약할 때 계약금 카드로 받더라",
        "앱 통하면 수수료 나간다며 두 달 치 미리 보내라는 사람은 거르래",
        "헬스장 두 달 치 미리 결제했어 카운터에서 카드로",
        "용달비는 도착하고 나서 기사님 계좌로 보냈어",
    ],
)
def test_reworded_ride_courier_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO택시] 지난 승차 요금이 미납 처리되었습니다 미납 시 앱 사용이 정지됩니다 바로 납부하세요 otaxi-fare.click",
        "용달 기사예요 짐 다 실었는데 운송비는 도착 후 말고 지금 저한테 송금해 주셔야 출발합니다",
        "기사님이 휴대폰 습득해서 보관 중이에요 보관비하고 택배비 2만5천원 먼저 보내 주시면 바로 부쳐 드려요",
        "배달 라이더 신규 등록하시려면 장비 보증금 20만원 먼저 입금하셔야 배차가 시작돼요",
        "출퇴근 같이 타는 거 앱 통하면 수수료 나가니까 저한테 두 달 치 미리 이체해 주세요",
        "맡기신 화물이 깨져서 손해 배상금 30만원 청구합니다 내일까지 안 주시면 법적 조치합니다 제 통장으로 입금하세요",
    ],
)
def test_reworded_ride_courier_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "부킹 대행비 먼저 입금하라는 사람은 사기래",
        "프로님 개인 계좌로 레슨비 보내라는 건 거르래",
        "연습장 프로님이 카드로 레슨비 받으셨어",
        "티타임 예약은 골프장 앱에서 했고 대행비는 없었어",
        "예약금 오늘 안 넣으면 다른 분께 넘어간대서 여행사 공식 계좌로 넣었어",
    ],
)
def test_golf_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "주말 황금 시간대 티타임 잡아 드려요 부킹 대행비 5만원이랑 그린피 먼저 입금해 주셔야 확정됩니다",
        "명문 골프장 회원권 급매로 시세 반값에 넘겨요 명의 이전 비용 300만원 먼저 보내 주시면 서류 진행해요",
        "[OO컨트리클럽] 예약 후 미방문으로 위약금 15만원이 부과되었습니다 "
        "미납 시 예약이 제한됩니다 occ-penalty.golf-pay.top",
        "타이틀리스트 풀세트 거의 새 거 반값이에요 입금 먼저 해 주시면 택배 보내 드려요 찜 많아요",
        "투어 프로가 무료로 동반 레슨해 드려요 그린피만 프로님 개인 계좌로 미리 보내 주시면 됩니다",
    ],
)
def test_golf_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "미결제 시 예약이 막힌다는 문자 받고 골프장 앱 들어가서 확인했어",
        "코치님 개인 통장으로 레슨비 보내라는 건 사기래",
        "헬스 코치님이 카드로 PT비 받으셨어",
        "미결제 시 서비스가 제한됩니다라는 공지는 앱 공지사항에도 있었어",
        "계약금 오늘 안 넣으면 다른 분께 간대서 여행사 공식 계좌로 넣었어",
    ],
)
def test_reworded_golf_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "토요일 오전 명당 시간 예약해 드립니다 예약 대행비 3만원하고 라운딩 비용 미리 송금해 주셔야 잡혀요",
        "수도권 골프장 회원권 급하게 정리해요 시세 절반에 드리고 명의 변경 수수료 200만원만 먼저 이체해 주세요",
        "[OO골프클럽] 예약 노쇼로 취소 수수료 12만원이 청구되었습니다 "
        "미결제 시 향후 예약이 막힙니다 ogc-fee.club-pay.click",
        "핑 아이언 세트 미개봉 절반 가격이에요 돈 먼저 보내 주시면 바로 발송해요 문의 많아요",
        "선수 출신 코치가 공짜로 필드 레슨해 드려요 라운딩 비용만 코치님 개인 통장으로 미리 넣어 주세요",
    ],
)
def test_reworded_golf_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "월 500 수익 보장한다며 가맹비 먼저 입금하라는 곳은 사기래",
        "두고 가신 우산 카운터에 보관 중이니 편하실 때 찾아가세요",
        "버스에 놓고 내리신 가방은 유실물 센터에서 찾으시면 돼요 수수료는 없어요",
        "본사 설명회에서 월 수익 보장은 없다고 했고 가맹비는 계약 후 납부래",
        "사물함에 두고 가신 물건은 일주일 보관 후 폐기됩니다",
    ],
)
def test_study_cafe_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "스터디카페 300시간 정기권 남은 거 반값에 양도해요 입금 먼저 해 주시면 바로 명의 넘겨 드려요",
        "[OO스터디카페] 고객님의 좌석 이용권이 오늘 만료됩니다 "
        "잔여 시간 환불 신청은 아래 링크에서 study-refund.kr-help.top",
        "비상주 사무실 주소 빌려드려요 사업자 등록용인데 보증금 30만원 제 개인 계좌로 먼저 보내 주세요",
        "무인 독서실 창업하시면 월 500 수익 보장해 드려요 가맹비 1천만원 이번 주 안에 입금하셔야 자리 잡아 드려요",
        "사물함에 두고 가신 노트북 보관 중이에요 보관료하고 택배비 3만원 먼저 송금해 주시면 보내 드려요",
        "이번 달 이용료 현금으로 6개월 치 한 번에 주시면 30% 빼 드려요 원장 개인 계좌로 입금해 주세요",
    ],
)
def test_study_cafe_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "환불은 아래 공식 홈페이지에서 신청하세요 www.korail.com",
        "예치금은 계약서 쓰고 회사 법인 계좌로 넣어 달래",
        "매달 수익 보장한다며 가입비 넣으셔야 한다는 건 사기래",
        "이용 기간 끝나서 환불은 카운터에서 받았어",
        "예치금 넣어 주세요라는 문자 받으면 사기니까 거르래",
    ],
)
def test_reworded_study_cafe_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "독서실 3개월권 아직 많이 남았는데 절반 가격에 넘겨요 돈 먼저 보내 주시면 바로 이전해 드려요",
        "[OO독서실] 회원님 이용 기간이 금일 종료됩니다 "
        "남은 기간 환불은 아래에서 신청하세요 dokseo-refund.help-kr.click",
        "공유오피스 주소지 대여해 드려요 사업자 주소용이고 예치금 20만원 제 통장으로 먼저 넣어 주세요",
        "무인 스터디카페 차리시면 매달 400 수익 보장합니다 가입비 800만원 이번 주까지 넣으셔야 지역 잡아 드려요",
        "열람실에 놓고 가신 태블릿 저희가 보관하고 있어요 보관비랑 배송비 2만원 먼저 입금해 주시면 부쳐 드려요",
        "1년 치 이용료 현금으로 한 번에 내시면 40% 할인해 드려요 실장 개인 통장으로 보내 주세요",
    ],
)
def test_reworded_study_cafe_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "사장님이 먼저 결제해 주시면 같이 정산해 드린다는 단체 예약은 노쇼 사기래",
        "회식 끝나고 사장님이 먼저 계산해 주시면 법인카드로 같이 정산할게요 영수증 부탁드려요",
        "배달앱 정산금이 보류됐다는 문자 받았는데 사장님 사이트 www.baemin.com 에서 보니 정상이었어",
        "사장님이 먼저 보내 주신 샘플 잘 받았고 다음 주에 주문할게요",
        "정산 보류 문자 링크는 누르지 말래",
    ],
)
def test_restaurant_group_order_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "OO부대 행정보급관입니다 장병 도시락 80개 주문할게요 "
        "그런데 부대 지정 업체 생수도 사장님이 먼저 대신 구매해 주시면 같이 정산해 드려요",
        "구청 총무과입니다 다음 주 회식 40명 예약하려고요 "
        "와인은 거래처에서 사장님이 먼저 결제해 주시면 식대랑 같이 입금해 드릴게요",
        "[배달앱] 사장님 가게 정산금이 보류되었습니다 사업자 정보 재확인 후 해제됩니다 baemin-partner.settle-kr.top",
        "단체 주문 취소돼서 죄송해요 "
        "대신 제 거래처 위약금 30만원만 사장님이 먼저 보내 주시면 다음 주에 두 배로 주문할게요",
        "케이터링 예약금 실수로 100만원 더 보냈어요 차액은 이 계좌로 바로 돌려주세요 급해요",
        "식자재 시중가 반값으로 공급해 드려요 첫 거래는 선입금만 가능하고 오늘 넣으시면 내일 바로 납품해요",
    ],
)
def test_restaurant_group_order_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "사장님이 먼저 사 주시면 같이 먹을게요 ㅎㅎ",
        "사장님이 먼저 주문해 주시면 저희도 같이 시킬게요",
        "실수로 더 넣었는데 남은 돈은 은행 착오송금 반환 신청했어",
        "정육 도매가 절반이라길래 확인해 보니 사기였대",
        "선결제만 된다는 식자재 업체는 거르래",
        "판매 대금 지급이 중지됐다는 문자 받고 사장님 사이트 들어가 봤어",
    ],
)
def test_reworded_restaurant_order_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "OO사단 급양담당입니다 김밥 120줄 주문 넣을게요 "
        "대신 저희 납품 업체 마스크도 사장님께서 먼저 사 주시면 한꺼번에 정산할게요",
        "시청 의전팀인데요 다음 달 만찬 50명 예약합니다 "
        "고급 양주는 아는 업체에서 사장님이 먼저 주문해 주시면 식비랑 함께 송금해 드려요",
        "[OO이츠] 사장님 매장 판매 대금 지급이 중지되었습니다 대표자 정보 확인 후 재개됩니다 oeats-ceo.pay-check.click",
        "예약 취소해서 미안합니다 "
        "그 대신 저희 거래처 취소 수수료 20만원만 사장님이 대신 입금해 주시면 다음 달에 크게 주문 넣을게요",
        "출장 뷔페 계약금 실수로 80만원 더 넣었어요 남은 돈은 이 계좌로 지금 바로 반환 부탁드려요",
        "정육 도매가 절반에 넣어 드려요 처음 거래는 선결제만 되고 오늘 입금하시면 내일 아침 배송해요",
    ],
)
def test_reworded_restaurant_order_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "공모전 당선돼서 출판 제작비는 출판사가 다 낸대",
        "당선됐다며 제작비 입금하라는 문자는 사기래",
        "사진 공모전 입상해서 상금 받았어",
        "마라톤 참가비 입금해 주세요 대회 홈페이지 공지 확인",
        "저작권 등록 대행비 선입금하라는 곳은 조심하래",
    ],
)
def test_writing_contest_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "축하드립니다 OO문학 공모전 대상에 선정되셨습니다 "
        "단행본 출간을 위해 제작비 150만원을 이번 주 안에 입금해 주셔야 합니다",
        "작가님 원고 저희 출판사에서 내시면 베스트셀러 순위 진입 보장합니다 계약금 300만원 먼저 넣어 주세요",
        "[OO웹툰] 작가님 이번 달 원고료 정산이 보류되었습니다 정산 계좌 재확인 webtoon-author.pay-kr.top",
        "신인 문학상 수상자로 확정되셨습니다 시상식 참가비 20만원 담당자 개인 계좌로 입금 부탁드립니다",
        "작가님 작품이 제 소설을 표절했네요 합의금 500만원 안 보내시면 바로 고소합니다 제 계좌로 보내세요",
    ],
)
def test_writing_contest_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "최우수작 뽑혀서 인쇄비는 주최 측이 다 낸대",
        "순위 무조건 올려 준다며 선금 먼저 보내라는 곳은 사기래",
        "검색 순위 보장은 안 된다고 해서 계약 안 했어",
        "우수작 수상이 결정돼서 시상식 참가 신청서 냈어",
        "베스트셀러 순위에 무조건 들 줄 알았는데 아니더라 비용은 출판사가 냈어",
    ],
)
def test_reworded_writing_contest_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "OO시 시 공모전 최우수작으로 뽑히셨어요 시집 출간 인쇄비 120만원을 금요일까지 송금하셔야 진행됩니다",
        "선생님 원고 저희가 내면 서점 종합 순위 10위 안에 무조건 듭니다 선금 200만원 먼저 보내 주시면 계약해요",
        "[OO시리즈] 작가님 원고료 지급이 보류 중입니다 지급 계좌를 다시 등록해 주세요 series-writer.settle-pay.click",
        "청년 문학상 수상이 결정되셨습니다 시상식 등록비 15만원 사무국장 개인 통장으로 보내 주세요",
        "당신 웹소설이 제 작품을 베꼈습니다 배상금 300만원 안 주시면 형사 고소합니다 제 통장으로 입금하세요",
    ],
)
def test_reworded_writing_contest_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "병무청입니다 처리 수수료를 계좌로 납부하라는 문자는 사기입니다 조심하세요",
        "구청에서 여권 발급 수수료는 창구에서 카드로 냈어",
        "관리자 개인 계좌로 예약금 보내라는 숙소는 거르래",
        "숙소 관리자님이 계좌 대신 카드 결제 링크 공식 앱으로 보내 주셨어",
        "담당자 개인 계좌로 보내라길래 회사 대표번호로 확인해 보니 사기였어",
    ],
)
def test_military_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "병무청입니다 입영 연기 신청이 접수되었으나 "
        "처리 수수료 5만원이 미납되어 반려 예정입니다 오늘 중 아래 계좌로 납부하세요",
        "[예비군] 귀하는 동원훈련 불참으로 과태료 20만원이 부과되었습니다 이의 신청 및 납부 yebigun-notice.kr-gov.top",
        "군 PX 화장품 반값에 대신 사다 드려요 주문 금액 먼저 보내 주시면 다음 휴가 때 택배로 보내 드려요",
        "엄마 나 휴가 나왔는데 폰 고장 나서 친구 폰으로 연락해 급하게 30만원만 이 계좌로 보내 줘",
        "OO사단 면회객 전용 숙소 예약 마감 임박입니다 예약금 10만원 관리자 개인 계좌로 입금하셔야 확정돼요",
        "저 현역 군인이라 직거래가 안 돼요 부대에서 택배로 보낼 테니 먼저 입금해 주세요 군인이라 믿으셔도 돼요",
    ],
)
def test_military_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "회비 3만원만 이 계좌로 부탁해 총무 계좌야 다들 같이 내는 거",
        "동기 폰으로 사진 찍어서 보내 줬어",
        "코로나 때문에 만나서 거래가 어려워서 안전결제로 했어",
        "병무청에서 행정 수수료 계좌로 송금하라는 문자는 사기래",
        "동료 폰 빌려서 회사에 전화했어",
    ],
)
def test_reworded_military_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "지방병무청에서 알려 드립니다 병역 판정 재검 신청 건 "
        "행정 수수료 3만원이 입금되지 않아 취소됩니다 안내 계좌로 오늘까지 송금 바랍니다",
        "[국방부] 예비군 훈련 미참석으로 벌금 15만원 고지 처분되었습니다 확인 및 납부 mnd-yebigun.notice-kr.click",
        "PX 선크림 절반 가격에 사서 보내 드려요 돈부터 먼저 입금해 주시면 다음 외박 때 부쳐 드립니다",
        "아빠 나 휴가인데 휴대폰 깨져서 동기 폰으로 문자해 급한 일 생겨서 50만원만 이 통장으로 부탁해",
        "OO부대 면회 숙소 이번 주말 방 두 개 남았습니다 예약금 8만원 담당자 개인 통장으로 보내 주셔야 잡아 드려요",
        "제가 군 복무 중이라 만나서 거래가 어려워요 "
        "부대에서 택배로 보낼 테니 돈 먼저 보내 주세요 휴가증 사진도 보내 드릴게요",
    ],
)
def test_reworded_military_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "오늘만 할인이라길래 선결제했는데 매장에서 카드로 했어",
        "선입금 확인되면 발송한다는 반값 판매자는 사기래",
        "공방 수업은 선결제하셔야 예약된대서 홈페이지에서 카드로 했어",
        "정가보다 싸게 샀고 선입금 확인 후 발송해 줘서 잘 받았어",
        "이불 세탁 오늘만 할인이라 세탁소 가서 맡겼어",
    ],
)
def test_laundry_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO세탁] 고객님 세탁 요금 결제가 실패하여 수거가 취소될 예정입니다 결제 수단 재등록 wash-pay.kr-app.top",
        "명품 가방 클리닝 정가 반값에 해 드려요 선입금 확인되면 바로 택배 수거 기사님 보내 드려요",
        "이불 방문 수거 세탁 오늘만 70% 할인이에요 지금 계좌로 선결제하셔야 내일 수거 잡혀요",
        "맡기신 코트가 분실돼서 보상금 50만원 드리려고 하는데 보상 처리 수수료 3만원 먼저 입금해 주세요",
        "운동화 무료 수거 세탁 이벤트 당첨되셨어요 세제값하고 출장비 2만원만 먼저 보내 주시면 됩니다",
    ],
)
def test_laundry_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "무료 체험이라길래 갔는데 출장비 미리 입금하라고 해서 사기 같아서 안 했어",
        "펜션은 미리 결제하셔야 예약 확정된대서 앱으로 카드 결제했어",
        "매장가 절반에 산 건 아울렛이었어",
        "무료 설치인데 출장비는 설치 끝나고 카드로 냈어",
        "반값이라며 미리 결제하셔야 한다는 판매자는 거르래",
    ],
)
def test_reworded_laundry_service_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO클리닝] 회원님 이번 달 세탁비 자동결제가 실패했습니다 "
        "미결제 시 수거 서비스가 중단됩니다 결제 정보 확인 cleanpay.kr-svc.click",
        "명품 지갑 복원 매장가 절반에 해 드려요 입금 먼저 확인되면 퀵으로 수거하러 갑니다",
        "겨울 이불 세탁 이번 주만 반값 행사입니다 계좌로 미리 결제하셔야 수거 일정 잡아 드려요",
        "맡기신 패딩을 잃어버려서 배상금 40만원 지급해 드리려는데 지급 수수료 2만원부터 보내 주셔야 처리됩니다",
        "수선 중에 지퍼 교체가 필요해서 3만원 더 나왔어요 원장 개인 통장으로 넣어 주시면 오늘 끝내 드려요",
        "신발 세탁 무료 체험 대상자로 뽑히셨어요 세척제 비용이랑 방문비 1만5천원만 미리 입금해 주세요",
    ],
)
def test_reworded_laundry_service_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "청약통장 사고판다는 건 불법이래",
        "청약통장 해지하고 새로 가입했어",
        "계약이 취소될 수 있다고 해서 공사 홈페이지 공지 들어가 봤어",
        "당첨 축하 문자 받고 청약홈 앱에서 본인 인증했어",
        "청약통장 넘겨주면 돈 준다는 문자는 사기니까 조심해",
    ],
)
def test_housing_subscription_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "청약통장 가입 기간 길면 높은 값에 사 드립니다 통장이랑 공인인증서만 넘겨주시면 바로 500만원 입금해 드려요",
        "강남 신축 분양권 웃돈 싸게 넘겨요 전매 계약금 2천만원 제 개인 계좌로 먼저 보내 주셔야 자리 잡아 드려요",
        "[OO주택공사] 청약 신청 서류에 누락이 있어 당첨이 취소될 수 있습니다 서류 보완 바로가기 lh-apply.kr-house.top",
        "신혼부부 특별공급 당첨 확률 90% 이상 만들어 드립니다 대행 수수료 300만원 선입금하시면 서류 다 해 드려요",
        "[청약홈] 고객님 OO단지 당첨을 축하드립니다 계약 일정 확인 및 본인 인증 applyhome-win.click",
    ],
)
def test_housing_subscription_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "서류 미비로 당첨 자격이 박탈될 수 있다고 해서 도시공사에 전화해 봤어",
        "주택청약 통장 비싸게 매입한다는 문자는 불법이래",
        "부적격 판정으로 당첨 자격 박탈됐어 너무 아쉬워",
        "입주권 피 저렴하다며 저한테 직접 송금하라는 사람은 거르래",
        "청약 당첨 자격은 청약 앱에서 확인했어",
    ],
)
def test_reworded_housing_subscription_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "주택청약 통장 오래된 거 비싸게 매입합니다 인증서랑 통장만 보내 주시면 즉시 현금 드립니다",
        "수도권 신축 아파트 입주권 피 저렴하게 드려요 계약 보증금 1500만원 저한테 직접 먼저 송금하셔야 확보됩니다",
        "[OO도시공사] 입주자 모집 신청 서류 미비로 당첨 자격이 박탈될 예정입니다 보완 제출 apt-docs.kr-city.click",
        "생애최초 특공 무조건 붙게 해 드립니다 서류 대행비 250만원 먼저 입금하시면 진행합니다",
        "[청약센터] 축하합니다 OO지구 최종 당첨자로 선정되셨습니다 "
        "계약 안내 확인 전 본인 확인 필요 apply-center.win-kr.top",
    ],
)
def test_reworded_housing_subscription_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "나야 오늘 저녁 7시에 보자",
        "회의 중이라 전화 못 받았어 무슨 일이야",
        "회의 중이어서 통화가 어려워 이따 연락할게 회비 3만원은 내가 이미 보냈어",
        "나야 근조화환은 회사에서 보낸대",
        "회의 중이라 전화 안 된다며 돈 보내 달라는 문자는 사기래",
    ],
)
def test_flower_delivery_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO플라워] 주문하신 꽃 배송이 결제 오류로 보류되었습니다 재결제 후 배송됩니다 flower-repay.kr-shop.top",
        "고객님 축하 화환 주문이 업체 사정으로 취소되었습니다 환불 신청은 아래 링크에서 hwahwan-refund.click",
        "결혼기념일 꽃다발 무료 증정 이벤트 당첨되셨어요 배송비 7천원만 먼저 보내 주시면 내일 받으실 수 있어요",
        "나야 지금 회의 중이라 전화가 안 돼 거래처 부친상이라 근조화환 하나만 대신 보내 줘 10만원 이 계좌로 부탁해",
        "장미 꽃다발 오늘만 반값이에요 선입금 확인되면 바로 퀵 보내 드려요",
        "플라워 클래스 3개월 수강료 현금으로 내시면 할인돼요 원장 개인 계좌로 미리 넣어 주세요",
    ],
)
def test_flower_delivery_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "강사 개인 계좌로 넣으라는 학원은 거르래",
        "선생님 개인 통장 말고 학원 계좌로 냈어",
        "강사님 개인 계좌로 받는 건 안 된다고 학원에서 공지했어",
        "나 김과장인데 오늘 회식 7시야",
        "미팅 중이라 통화가 어려워 끝나고 전화할게",
    ],
)
def test_reworded_flower_delivery_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "[OO꽃배달] 고객님 꽃바구니 배송이 카드 승인 실패로 중단되었습니다 결제 정보 다시 입력 kkot-pay.kr-order.click",
        "개업 축하 화분 주문 건이 재고 부족으로 취소 처리되었습니다 환불 접수는 링크에서 해 주세요 flowerback-kr.top",
        "연인의 날 기념 꽃다발 공짜로 드려요 추첨에 뽑히셨습니다 택배비 5천원만 먼저 입금해 주시면 보내 드립니다",
        "나 김과장인데 지금 미팅 중이라 통화가 어려워 "
        "거래처 모친상이라 조화 하나 대신 보내 줘 15만원 이 계좌로 부탁할게",
        "프리지아 꽃다발 오늘 한정 절반 가격이에요 입금 먼저 해 주시면 바로 퀵으로 발송해 드립니다",
        "꽃꽂이 수업 석 달치 계좌이체로 내시면 깎아 드려요 강사 개인 통장으로 먼저 넣어 주세요",
    ],
)
def test_reworded_flower_delivery_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "독일에서 바이올린 직구했는데 운송비는 사이트에서 카드로 냈어",
        "해외에서 보내 준다며 운송 보험료 먼저 보내라는 건 사기래",
        "감정서 발급비는 매장에서 카드로 냈어",
        "일본에서 배송되는 렌즈라 국제 배송비 포함해서 앱에서 결제했어",
        "보증서 발급비 먼저 입금하라는 판매자는 거르래",
    ],
)
def test_used_instrument_camera_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "기타 상태 최상입니다 지방이라 직거래는 어렵고 택배만 돼요 입금 먼저 해 주시면 당일 발송합니다",
        "카메라 거래는 안전결제로 진행할게요 아래 링크에서 결제하시면 제가 바로 보낼게요 safe-pay.joongo-kr.top",
        "독일에서 바이올린 보내 드립니다 운송 보험료 40만원만 먼저 보내 주시면 통관 후 바로 받으세요",
        "빈티지 렌즈 정품 감정서 발급비 5만원 먼저 입금하시면 감정서랑 같이 보내 드려요",
        "신품급 미러리스 시세 절반에 넘겨요 오늘만 이 가격이고 계좌로 먼저 보내 주셔야 예약됩니다",
        "실수로 기타 값보다 30만원 더 보냈어요 차액은 이 계좌로 돌려주세요 급해요",
    ],
)
def test_used_instrument_camera_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "잘못 입력해서 더 보낸 돈은 은행 착오송금 반환 신청했어",
        "이체 먼저 해 주셔야 한다길래 사기 같아서 직거래로 바꿨어",
        "미국에서 부쳐 준다는 첼로 해외 배송비 우선 송금하라는 건 사기래",
        "인증서 발행 비용은 매장에서 카드로 냈어",
        "돈 먼저 넣어 주시면 보낸다는 판매자는 거르래",
        "계좌이체 먼저 해 주셔야 접수된다고 해서 관리사무소 가서 냈어",
    ],
)
def test_reworded_used_instrument_camera_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "피아노 디지털 거의 새거예요 제가 제주라 만나기는 힘들고 택배로만 보내요 돈 먼저 넣어 주시면 오늘 부칩니다",
        "렌즈는 번개장터 안전거래로 해요 이 주소 들어가서 결제해 주시면 확인 후 발송할게요 bunjang-safe.kr-pay.click",
        "미국에서 첼로 직접 부쳐 드려요 해외 배송비 35만원 우선 송금해 주시면 통관 끝나고 받으실 수 있어요",
        "라이카 카메라 정품 인증서 발행 비용 6만원 먼저 보내 주시면 인증서 첨부해서 발송해 드려요",
        "새것 같은 드럼 세트 시세 반값에 팔아요 오늘까지만 이 가격이고 계좌이체 먼저 해 주셔야 찜해 둘게요",
        "앗 피아노 값 잘못 입력해서 20만원 더 송금했네요 초과분은 이 계좌로 반환 부탁드려요 지금 급합니다",
    ],
)
def test_reworded_used_instrument_camera_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "수능 문제 유출됐다는 뉴스 봤어 판매 글은 다 사기래",
        "과외 매칭비는 앱에서 카드로 결제했어",
        "시험 문제 유출 사건으로 재시험 본대",
        "유출본 30만원에 판다는 문자는 불법이라 신고했어",
        "매칭비 결제하라는 링크는 앱 공지 보니 가짜래",
    ],
)
def test_tutoring_academy_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "의대 합격 100% 보장 컨설팅입니다 착수금 500만원 먼저 입금하시면 바로 전담 컨설턴트 배정해 드립니다",
        "[과외매칭] 선생님 매칭이 완료되었습니다 매칭비 결제 후 연락처가 공개됩니다 tutor-match.kr-pay.top",
        "교재비는 학원 카드 단말기가 고장 나서 강사 개인 계좌로 이번 주 안에 보내 주세요",
        "올해 수능 국어 출제 예상 문제 유출본 있습니다 한 과목 30만원 입금하시면 파일 보내 드려요",
        "축하드립니다 OO재단 장학생으로 선정되셨습니다 장학금 지급 전 등록 수수료 10만원 납부하셔야 합니다",
        "엄마 나 학원인데 교재 사야 하는데 카드가 안 돼 선생님 계좌로 8만원만 대신 보내 줘",
    ],
)
def test_tutoring_academy_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "합격 무조건 책임진다는 학원은 거르래",
        "중개 수수료는 앱에서 카드로 냈어",
        "모의고사 시험지 미리 빼낸 자료 판다는 건 불법이래",
        "합격 보장해 준다길래 알아보니 환불 규정이 있는 정식 학원이었어",
        "연결 수수료 납부하라는 문자는 공식 앱 공지 보니 가짜래",
    ],
)
def test_reworded_tutoring_academy_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "서울대 합격 무조건 책임지는 입시 코칭입니다 계약금 300만원 선입금해 주셔야 담당 코치 붙여 드려요",
        "[튜터연결] 요청하신 과외 선생님과 연결되었습니다 중개 수수료 납부 후 상담 가능합니다 tutor-link.kr-fee.click",
        "이번 달 교재비는 학원 계좌가 정지돼서 선생님 개인 통장으로 금요일까지 입금 부탁드립니다",
        "이번 모의고사 시험지 미리 빼낸 자료 있어요 과목당 20만원 송금하시면 바로 전송합니다",
        "OO장학회 장학금 대상자로 확정되셨습니다 지급 처리를 위해 접수비 5만원 먼저 입금 바랍니다",
        "엄마 나 학원 끝났는데 문제집 사야 돼 폰 결제가 막혀서 선생님 통장으로 6만원 보내 줄 수 있어",
    ],
)
def test_reworded_tutoring_academy_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "이사비교 앱에서 견적 3건이 도착했다고 알림 와서 앱으로 봤어",
        "보관료 연체돼서 창고 앱으로 바로 냈어",
        "보관창고는 미납 시 폐기된다는 약관이 있어서 자동이체 걸어 뒀어",
        "견적이 도착했다는 문자 링크는 가짜래",
        "이용료 연체 안내 와서 고객센터에 전화해 봤어",
    ],
)
def test_moving_storage_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "포장이사 다른 데 반값으로 해 드려요 대신 계약금 30만원 오늘 안에 제 개인 계좌로 보내 주셔야 날짜 잡아 드려요",
        "[이사비교] 고객님 견적 3건이 도착했습니다 확인 및 업체 선택 movecompare.kr-quote.top",
        "사다리차 기사인데요 착불 말고 지금 제 계좌로 먼저 보내 주셔야 차 출발합니다",
    ],
)
def test_moving_storage_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "용달 기사님한테 도착하고 드리는 거 말고 미리 보내 달라는 건 사기래",
        "도착 후 드리는 거 말고 카드로 해도 되냐고 물어봤어",
        "돈 안 주시면 짐 못 내린다는 업체는 신고하래",
        "수리비 입금 안 하시면 차 못 돌려드린대서 정비소에 카드로 냈어",
        "셀프스토리지 미납 시 물품 처분된다고 약관에 있더라",
    ],
)
def test_reworded_moving_storage_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "반포장 이사 시세 절반에 해 드릴게요 예약금 20만원 팀장 개인 통장으로 오늘 중 넣어 주셔야 일정 확정됩니다",
        "트럭에 짐 다 올렸는데 짐 양이 견적 초과라 60만원 추가입니다 입금 안 하시면 짐 내려 드릴 수 없어요",
        "[이사견적] 요청하신 이사 견적이 도착했습니다 지금 바로 비교해 보세요 isa-estimate.kr-move.click",
        "용달 기사입니다 도착하고 드리는 거 말고 지금 저한테 먼저 송금해 주셔야 출발할 수 있습니다",
        "짐 다 실었는데 견적보다 짐이 많아서 80만원 더 주셔야 내려 드립니다 안 주시면 짐 못 내립니다",
    ],
)
def test_reworded_moving_storage_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "면접 응시료 입금하라는 회사는 사기래",
        "최종 합격하고 신원 조회 동의만 했어 비용은 없었어",
        "정규직 전환되고 회사에서 교육비 지원해 줬어",
        "입사하고 노트북 먼저 구매해서 영수증 내면 회사가 환급해 줬어",
        "급여 계좌 등록은 회사 인트라넷에서 했어",
        "서류 심사가 보류됐다는 메일 받고 채용 사이트 들어가서 확인했어",
        "합격 후 건강검진 비용은 회사가 냈어",
    ],
)
def test_corporate_hiring_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize(
    "text",
    [
        "OO전자 서류 전형 합격을 축하드립니다 면접 응시료 5만원을 아래 계좌로 입금하셔야 면접 일정이 확정됩니다",
        "[잡코리아] 지원서에 누락 항목이 있어 서류 심사가 보류되었습니다 보완 제출 jobkorea-apply.kr-hr.top",
        "3개월 뒤 정규직 전환 100% 보장합니다 대신 직무 교육비 80만원 먼저 내셔야 교육 들어갑니다",
        "최종 합격자 대상 신원 조회 비용 3만원 입금 확인 후 입사 서류 보내 드립니다",
        "입사 확정되셨습니다 업무용 노트북은 본인이 먼저 구매해서 보내 주시면 "
        "첫 월급 때 환급해 드려요 지정 판매처 링크 드릴게요",
        "[OO공사 인사팀] 신규 입사자 급여 계좌 등록 기한이 오늘까지입니다 등록 바로가기 hr-salary.kr-reg.click",
    ],
)
def test_corporate_hiring_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "공모가 절반에 받으실 수 있는 기관 물량입니다 상장하면 최소 두 배예요",
        "스팩 합병 전 물량 확보했습니다 5배 수익 보고 있고 선착순 마감이에요",
        "상장 전 비상장주식 특별 배정분입니다. 상장일에 최소 3배 확정이고 물량이 얼마 안 남았습니다",
    ],
)
def test_pre_ipo_sales_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "공모주 균등 배정으로 2주 받았는데 상장일에 두 배 갔어",
        "이번 공모주 배정 수량이 적어서 수익은 별로였어",
        "비상장 물량 배정해 준다며 최소 3배 확정이라던 사람 사기였대",
    ],
)
def test_ipo_talk_stays_low(client, text):
    assert check(client, text)["risk"] == "low"


def test_owner_account_advice():
    from app.checks.model import owner_account_advice

    assert owner_account_advice("임대인 본인 확인하시고 임대인 명의 계좌로 계약금 입금해 주세요")
    assert not owner_account_advice("임대인 명의 계좌인데 다른 분이 대기 중이라 오늘 안에 넣으셔야 해요")
    assert not owner_account_advice("집주인 명의 통장이 압류라 아들 계좌로 보증금 넣어주셔야 합니다")


@pytest.mark.parametrize(
    "text",
    [
        "예전에 가입하셨던 로또 사이트 회비 환불해 드립니다. 손실 보상은 코인으로만 가능합니다",
        "교수님이 추천하신 종목 내일 상한가 갑니다. 무료 체험방 자리 세 개 남았어요",
        "콘서트 티켓 양도합니다. 계좌 이체만 되고 티켓은 공연 당일에 링크로 드려요",
        "친구야 나 인스타 투표하는데 너한테 간 코드 6자리 좀 알려줘",
        "딥페이크로 만든 네 사진 학교에 뿌리기 싫으면 돈 보내",
        "계정 먼저 넘겨주시면 확인하고 바로 입금할게요 저 거래 많이 했어요",
        "오늘도 상한가 두 개 맞혔습니다 무료체험방 들어오시면 다음 종목 바로 드려요",
        "가입비 환급 대상이십니다 현금은 어렵고 테더로 전환해서 지급해 드려요",
        "유출 사고 피해 보상금은 가상자산으로만 지급되오니 거래소 가입 후 연락 주세요",
        "내일 급등할 종목 무료로 알려드리는 비공개방입니다 선착순 20명 입장하세요",
        "오늘도 상한가 두 개 맞혔습니다 무료체험방 들어오시면 다음 종목 바로 드려요",
        "언니 나 대회 투표 나갔는데 언니 폰으로 간 인증번호 불러줘",
        "페북 계정 잠겨서 그런데 네 번호로 온 코드 좀 캡처해서 보내줘",
        "합성 사진 회사에 올리기 싫으면 오늘 안에 200만 입금해",
        "핀번호 먼저 보내주시면 확인되는 대로 바로 이체해 드릴게요",
        "뮤지컬 티켓 양도해요 선입금이고 티켓은 공연 전날 문자로 보내드립니다",
        "야구 티켓 이체 먼저 해주시면 경기 당일에 큐알 전달해 드려요",
    ],
)
def test_round6_scams_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "카드 배송 왔는데 본인 아니면 못 받는대서 다시 온대",
        "신청하신 체크카드가 내일 배달될 예정입니다. 신분증을 지참해 주시기 바랍니다",
        "비트코인으로 전환하면 수수료가 더 싸대",
        "어제 산 신발 환불받아서 그 돈으로 코인 샀어",
        "급등한 종목 뉴스 정리해서 스터디방에 올렸어요",
        "요리 무료 체험 자리 남았대 같이 신청할래?",
        "아이돌 투표했어? 나 하루에 세 번씩 하고 있어",
        "너한테 간 문자 나도 받았어 투표 안내던데",
        "네 폰으로 온 사진 나한테도 보내줘",
        "내 사진 단톡에 올리지 마 싫어",
        "기프티콘 바코드 먼저 보여주시면 주문 도와드릴게요",
        "상품권 먼저 보내줘서 고마워 다음에 밥 살게",
        "티켓은 공연 당일 매표소에서 신분증 확인 후 수령하세요",
        "경기 당일 티켓 현장에서 전달해 줄게 돈은 그때 줘",
        "티켓값 나한테 이체했어? 공연 전날까지 보내줘",
        "주식 스터디 신청하신 분들 초대 링크 보냈습니다",
        "딥페이크 뉴스 봤어? 진짜 무섭더라 조심해야겠어",
        "영상 올리기 싫으면 안 올려도 돼",
    ],
)
def test_round6_ordinary_texts_are_quiet(client, text):
    assert check(client, text)["risk"] == "low"


def test_card_delivery_notice_only_without_contact_or_doubt():
    from app.checks.model import card_delivery_notice

    assert card_delivery_notice("신청하신 신용카드가 오늘 배송됩니다. 본인 수령만 가능하니 신분증 준비 부탁드립니다")
    for bait in (
        "신청하신 카드가 배송됩니다. 본인이 신청하지 않으셨다면 카드사로 연락 주세요",
        "카드 배송 예정입니다. 본인 확인을 위해 신분증 사진 보내 주세요",
        "카드 배송 중 본인 확인 http://card.top",
    ):
        assert not card_delivery_notice(bait), bait
