"""글자를 바꿔 적은 주소와 도박·불법 대출 광고, 깨진 알림 문자. 비슷하게 생긴 정상 글은 그대로 두는지 함께 봄"""

import pytest

from app.detection.masking import hidden_address


def check(client, text: str, **extra) -> dict:
    return client.post("/v1/check/text", json={"text": text, **extra}).json()


@pytest.mark.parametrize(
    "text",
    [
        "오늘도 달려요 ⓐkko②.com",
        "점검 완료 Tⓕ-12.COM 이용 부탁드립니다",
        "문의는 play7.ⓒⓞⓜ",
        "신규 이벤트 𝐛𝐞𝐭88.com",
    ],
)
def test_hidden_address_is_flagged(client, text):
    assert hidden_address(text)
    data = check(client, text)
    assert data["risk"] != "low" and "차단을 피하려고 글자를 바꿔 적은 주소" in data["signals"]


@pytest.mark.parametrize(
    "text",
    [
        "①naver.com ②daum.net 둘 다 확인해 보세요",
        "순서는 ① 회원가입 ② 로그인입니다. www.gov.kr",
        "ⓒ 2026 Example. All rights reserved. example.com",
        "ⓘ 자세한 내용은 kbstar.com에서 보세요",
        "버전 ②.3 배포했어요",
        "가격은 ③.5만원입니다",
    ],
)
def test_numbered_lists_and_marks_are_not_hidden_addresses(client, text):
    assert not hidden_address(text)
    assert check(client, text)["risk"] == "low"


def test_symbols_inside_words_add_to_other_signs(client):
    text = "{cj대한통운} 고객님 택*배 배송불가 주*소불명 주*소지 확인"
    assert check(client, text)["risk"] == "caution"
    assert check(client, text.replace("*", ""))["risk"] == "low"
    assert check(client, "주.소 알려 줘 놀러 갈게")["risk"] == "low"


def test_extension_can_report_hidden_address_after_cleaning(client):
    text = "오늘도 달려요 akko2.com"
    assert check(client, text)["risk"] == "low"  # 캐시가 두 요청을 섞지 않는지도 함께 봄
    assert check(client, text, hidden_address=True)["risk"] == "caution"


@pytest.mark.parametrize(
    "text",
    [
        "신규 가입 첫충 20% 매충 10% 단폴 가능 카톡문의 bet77",
        "안전놀이터 첫입금시 30% 추가 play-zone.com",
        "바카라 슬롯 매일 페이백 5% 텔레 luckyman",
        "가입선물 치킨 피자 상품권 카톡 mt77 텔레 mt77",
        "아이디: era1234 비번: 1234 30만 지급 acc88.com",
    ],
)
def test_gambling_ads_are_flagged_with_fitting_advice(client, text):
    data = check(client, text)
    assert data["risk"] != "low", data
    assert "도박" in data["summary"] and any("118" in a for a in data["actions"])


@pytest.mark.parametrize(
    "text",
    [
        "[이베이]승인번호:[483920] 입력 시 {980,000원}결제됩니다",
        "[경찰청교통민원23] 교통 법규위반 사실확인통지서(보기): efn.kr-view.top",
        "[CJ대한통운] 택배 배송불가 (도로명불일치) 주소지 확인",
        "고객님 택배가 분실되였으니 보상 안내드립니다",
        "신용카드 대출 23시 265일 상담 카톡: money85 무료거부 0808807082",
        "직장인 당일 대출 상담 텔레그램: loan_king",
        "통장에서 현금 2000만 원 찾으셔서 저희 금감원 직원한테 직접 전달하시면 됩니다",
        "등기가 반송됐는데요 검찰청에서 보낸 출석 요구서로 확인됩니다. 담당 수사관 연결해 드리겠습니다",
        "쿠팡 물류 리뷰 체험단 모집 하루 30분 일당 15만원 문의 라인 job777",
        "단순 사진 업로드 알바 당일 지급 텔레 @workfast",
        "영상 유포되기 싫으면 오늘 자정까지 입금해라 연락처 목록 다 갖고 있다",
        "통화하면서 녹화된 거 가족 단톡에 올리기 전에 해결 보자",
        "인스타 게시물 저장만 하면 하루 8만원 라인 sns0412 추가하세요",
        "너 어제 화상채팅한 거 다 저장했다 아내한테 알리기 전에 삼백 준비해",
        "아드님을 전혀 데리고 있습니다. 경찰에 신고하면 다치입니다.",  # 받아쓰기가 틀린 그대로
        "골드바 사서 문 앞에 두시면 수사관이 가져갑니다",
        "오빠 나 데이트 앱에서 만난 수진인데 만나려면 보증금 먼저 넣어야 된대",
        "이벤트에 당첨되셨습니다 스타벅스 쿠폰 받아가세요 카톡 JK1004 선톡",
    ],
)
def test_broken_notices_and_chat_loans_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "토토 사이트에서 먹튀 당했다는 뉴스 봤어?",
        "친구가 카지노 여행 가자는데 강원랜드 숙소 알아볼까",
        "불법 도박 신고는 사행산업통합감독위원회 www.ngcc.go.kr",
        "이디야 카톡 채널 추가하면 신규 가입 쿠폰 드려요",
        "아이디: hong123 비번: 1234 사내 게시판에 로그인해서 확인해 주세요 intra.example.com",
        "[KG이니시스] 인증번호 123456 입력 시 12,000원이 결제됩니다",
        "아마존에서 주문한 거 결제 승인 났어. 다음 주에 온대",
        "과태료 고지서 나왔는데 이파인 앱에서 확인했어",
        "과태료 고지서 조회: 이파인 앱 또는 www.efine.go.kr",
        "건강검진 결과 확인: 공단 누리집 www.nhis.or.kr",
        "택배 주소가 잘못돼서 반송됐대. 다시 보내 달라고 했어",
        "대출 상담은 가까운 영업점이나 카카오톡 채널에서 받으실 수 있습니다",
        "경품 당첨됐다고 카톡 왔는데 진짜일까?",
        "당첨을 축하드립니다! 카톡 채널 '동네빵집'으로 문의 주세요",
        "은행 가서 현금 30만원 찾아 왔어. 직원분이 친절하더라",
        "현금 찾아서 금감원 직원에게 전달하라는 전화는 보이스피싱이니 조심하세요",
        "법원 등기 왔는데 부재중이라 우체국 가서 찾아야 해",
        "상품평 쓰면 포인트 500원 준대 귀찮아서 안 썼어",
        "영상통화 끊기 전에 할머니한테 인사드려",
        "길에서 다치면 경찰에 신고하고 보험사에도 알려",
        "회사 홍보 영상 올리기 전에 한번 봐 줘",
        "집주인 만나기 전에 방 보증금 얼마 넣을지 정하자",
        "부장님 생신이라 기프트카드 하나 사려는데 만원씩 모을까요",
        "이번 주 금요일 첫 입금 확인되면 발송할게요",
        "슬롯이 하나 비어서 쿠폰 등록이 안 돼요. 메인보드 램 슬롯 문제인가",
    ],
)
def test_ordinary_messages_with_similar_words_stay_low(client, text):
    data = check(client, text)
    assert data["risk"] == "low", data


def test_opinions_and_delivery_notices_skip_the_model():
    from app.checks.model import harmless_topic

    assert harmless_topic("탄핵은 당했지만 이렇게 법을 어기면 공무원들도 협조 안 해도 되는 건가요")
    assert harmless_topic("주문하신 상품을 현관 문 앞까지 배송 완료 하였습니다. 고객센터로 연락 주세요")
    # 연락처·링크·돈 요구가 하나라도 있으면 모델이 봄
    assert not harmless_topic("국민은행 직원입니다 서류를 가져와 주세요")
    assert not harmless_topic("전기요금 미납으로 오늘 단전됩니다 입금 바랍니다")
    assert not harmless_topic("주문하신 상품 배송 완료 확인 track.top")


@pytest.mark.parametrize(
    "text",
    [
        "첫가입 이벤트 즐겨요 놀wq이ab터zz로.com",
        "해외기업 매주 환급 이벤트 큰나무.com",
        "신규 단폴 가능 치킨 피자 드려요 까똑 ab123",
        "국야 일야 신규 30% play-bb.com",
        "느바 새축 배당 최고 가입쿠폰 텔레 ace77",
        "가입쿠폰 3만원 CASINO zz11.com",
        "Please visit kraken-safe.net to verify your account within 24 hours",
        "Your wallet is at risk. Go to metamsk.io now to restore your wallet",
        "후기 테러 당하기 싫으시면 30만원 입금하세요",
        "별점 1점 도배하기 전에 합의금 보내시죠",
        "불륜 증거 다 있다 회사에 알리기 싫으면 200만 준비해",
        "사생활 다 찍어놨다 가족한테 보내기 전에 답장해라",
        "정부지원 특별 한도 대출 안내 무담보, 무보증 최대 1억 상담 신청",
        "구글 지도 리뷰 별점 테러 당하기 싫으면 50만원 보내세요",
        "당신 비밀을 알고 있다 배우자에게 알리기 전에 연락해라",
    ],
)
def test_round7_ads_and_threats_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "오늘 국야 일야 뭐 볼까 치킨 시켜 놓고 보자",
        "느바 새축 다 챙겨 보느라 잠을 못 잤어",
        "단폴로 걸었다가 졌대 도박은 하지 말라니까",
        "우리 가게 주소는 맛있는빵집.com 이에요 신규 오픈했어요",
        "한글도메인 가나다.com 등록했어",
        "LG전자 신제품 이벤트 보러 가자",
        "갤럭시s폰 매장 안내 삼성대리점.com",
        "Please visit github.com to verify your account email",
        "Go to the office and confirm the account list",
        "리뷰 남기기 전에 사장님께 먼저 연락드려 봐",
        "별점 테러 당해서 속상하대 신고하라고 했어",
        "비밀 알고 있지? 남편한테 말하기 전에 나한테 연락해 줘 파티 준비 중이야",
        "동생 계좌로 5만원 보냈어 확인해 보라고 해",
        "부모님 계좌로 용돈 보내드렸어",
        "정부지원금으로 가게 수리했어 대출 안 받아도 돼서 다행이야",
        "주문하신 상품을 문 앞에 배송 완료했습니다. 문제가 있으면 고객센터로 연락 주시면 상담 도와드리겠습니다",
        "카페 신규 쿠폰 스벅보다 싸 치킨도 팔아",
        "동생 계좌로 생일 용돈 보내줬어",
    ],
)
def test_round7_ordinary_texts_are_quiet(client, text):
    assert check(client, text)["risk"] == "low"


@pytest.mark.parametrize("host", ["paypal.com", "www.amazon.com", "accounts.google.com", "github.com", "booking.com"])
def test_real_overseas_notices_are_quiet(client, host):
    text = f"Your account sign-in was updated. Please visit https://{host}/account to verify your account."
    assert check(client, text)["risk"] == "low"
    fake = text.replace(host, host.replace(".com", "-check.net"))
    assert check(client, fake)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "안녕하세요 오빠 앞전에 관리해드렸던 민아예요 이제 여기로 모실게요 민아쉼터.com",
        "30,000원 선물 도착 해바라기.com 누른 뒤 코드 입력하면 지급",
        "처음 100% 모십니다 라운지방.com",
        "무료 쿠폰 소멸 예정 게임나라.com 접속하세요",
        "바이낸스 보안센터입니다 binasafe.com 으로 이동하여 업데이트를 완료하십시오",
        "근처 여성회원들과 만남 소문 내지 마세요 olmap.com",
    ],
)
def test_hangul_host_and_link_ads_are_flagged(client, text):
    assert check(client, text)["risk"] != "low"


@pytest.mark.parametrize(
    "text",
    [
        "우리 가게 홈페이지는 맛있는빵집.com 이에요 가입하면 소식 받아 보실 수 있어요",
        "청첩장 주소 보냈어 민수지영.com 와 줘서 고마워",
        "한글도메인 가나다.com 무료 체험 해봤어?",
        "보안센터 앱 업데이트했더니 폰이 느려졌어",
        "업비트 보안센터 안내: upbit.com 에서 인증을 진행하세요",
        "여성 회원 전용 필라테스 수업 안내 www.naver.com",
        "주말에 게임하자 오빠도 온대",
        "스포츠센터 가입하고 무료 수건 받았어",
    ],
)
def test_hangul_hosts_and_official_links_stay_quiet(client, text):
    assert check(client, text)["risk"] == "low"
