"""사칭 대상이 되기 쉬운 브랜드와 공식 도메인 목록.

1차 시드 데이터다. 운영 단계에서는 DB의 protected_brand 테이블로 옮긴다.
공식 도메인은 추가 전에 반드시 직접 확인한다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Brand:
    name: str
    keywords: tuple[str, ...]  # 도메인 라벨에서 찾을 영문 키워드
    official_domains: tuple[str, ...]
    # False면 철자 변형(편집 거리)을 보지 않는다. 'icloud'처럼 한 글자만 바꾸면 흔한 낱말(cloud)이 되는 키워드용
    fuzzy: bool = True


BRANDS: tuple[Brand, ...] = (
    Brand("네이버", ("naver",), ("naver.com", "naver.me", "navercorp.com", "navercloudcorp.com")),
    Brand(
        "카카오",
        ("kakao",),
        (
            "kakao.com",
            "kakaocorp.com",
            "kakaopay.com",
            "kakaobank.com",
            # 계열사 첫 화면 제목으로 확인함
            "kakaomobility.com",
            "kakaocloud.com",
            "kakaoenterprise.com",
            "kakaogames.com",
            "kakaoent.com",
            "kakaostyle.com",
            "kakaopaysec.com",
        ),
    ),
    Brand("당근", ("daangn", "karrot"), ("daangn.com", "karrotmarket.com")),
    Brand("번개장터", ("bunjang",), ("bunjang.co.kr",)),
    Brand("중고나라", ("joongna", "joonggonara"), ("joongna.com",)),
    Brand("토스", ("toss",), ("toss.im", "tossbank.com", "tosspayments.com", "tossinvest.com")),
    Brand("쿠팡", ("coupang",), ("coupang.com", "coupangeats.com", "coupangplay.com")),
    Brand("KB국민은행", ("kbstar",), ("kbstar.com",)),
    Brand("신한", ("shinhan",), ("shinhan.com", "shinhancard.com", "shinhansec.com", "shinhanlife.co.kr")),
    Brand("우리은행", ("wooribank",), ("wooribank.com",)),
    Brand("CJ대한통운", ("cjlogis",), ("cjlogistics.com",)),
    Brand("우체국", ("epost",), ("epost.go.kr", "epostbank.go.kr")),
    # 각 공식 사이트 첫 화면 제목으로 확인함
    Brand("하나은행", ("hanabank",), ("hanabank.com",)),
    # nhbank.com 첫 화면 og:title "NH농협은행"으로 확인함
    Brand("NH농협", ("nonghyup", "nhbank"), ("nonghyup.com", "nhbank.com")),
    Brand("KB국민카드", ("kbcard",), ("kbcard.com",)),
    Brand("삼성카드", ("samsungcard",), ("samsungcard.com",)),
    Brand("롯데글로벌로지스", ("lotteglogis",), ("lotteglogis.com",)),
    Brand("한진택배", ("hanjin",), ("hanjin.com", "hanjin.co.kr", "hanjinkal.co.kr")),
    Brand("국민건강보험", ("nhis",), ("nhis.or.kr",)),
    Brand("국세청 홈택스", ("hometax",), ("hometax.go.kr",)),
    Brand("정부24", ("gov24",), ("gov.kr",)),
    # 실제 사이트 111곳을 URL 규칙에 돌려 보니 진짜 사이트에 경고가 떴다 (bccard.com이 kbcard.com의
    # 철자 변형으로, shinhancard.com·coupangeats.com·epostbank.go.kr이 브랜드 이름이 든 비공식 도메인으로).
    # 첫 화면 제목으로 확인함 (epostbank.go.kr은 정부 기관만 받는 go.kr)
    Brand("BC카드", ("bccard",), ("bccard.com",)),
    Brand("넷플릭스", ("netflix",), ("netflix.com",)),
    Brand("애플", ("appleid", "icloud"), ("apple.com", "icloud.com"), fuzzy=False),
    # 첫 화면 제목·인증서(롯데카드 *.lottecard.co.kr)·검색으로 확인함
    Brand("현대카드", ("hyundaicard",), ("hyundaicard.com",)),
    # 철자 변형을 보지 않는다: 롯데 계열사(lottemart 등)가 두 글자 차이다
    Brand("롯데카드", ("lottecard",), ("lottecard.co.kr",), fuzzy=False),
    # 'logen'은 넣지 않는다: login과 한 글자 차이라 로그인 주소가 모두 사칭으로 보인다
    Brand("로젠택배", ("ilogen",), ("ilogen.com",), fuzzy=False),
    Brand("올리브영", ("oliveyoung",), ("oliveyoung.co.kr",)),
    Brand("LG U+", ("lguplus",), ("lguplus.com",)),
    # 'tworld'는 철자 변형을 보지 않는다: world와 한 글자 차이다
    Brand("SK텔레콤", ("sktelecom", "tworld"), ("sktelecom.com", "tworld.co.kr"), fuzzy=False),
    # 'police'는 넣지 않는다: 다른 나라 경찰(met.police.uk)과 경찰 관련 사이트가 모두 사칭으로 보인다.
    # 수사기관 사칭 문자는 글 규칙(수사기관 사칭 + 링크)으로 잡는다
    # 국제 소포 통관 미끼가 많다. Wikidata DHL(Q489815)의 공식 웹사이트(P856)가 https://www.dhl.com.
    # 키워드는 두지 않는다: 'dhl'은 동행복권(dhlottery.co.kr)처럼 다른 도메인 안에도 들어 있다.
    # 진짜 dhl.com 링크를 미끼 링크로 보지 않게 하려는 것이고, 가짜 DHL 통관 문자는 글 규칙으로 잡는다
    Brand("DHL", (), ("dhl.com",), fuzzy=False),
)
