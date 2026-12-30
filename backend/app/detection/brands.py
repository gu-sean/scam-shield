"""사칭 대상이 되기 쉬운 브랜드와 공식 도메인 목록.

공식 도메인은 회사 이름으로 발급된 인증서나 그 회사 공식 사이트의 링크로 직접 확인하고 추가
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Brand:
    name: str
    keywords: tuple[str, ...]  # 도메인 라벨에서 찾을 영문 키워드
    official_domains: tuple[str, ...]
    # False면 철자 변형(편집 거리)을 보지 않음. 'icloud'처럼 한 글자만 바꾸면 흔한 낱말(cloud)이 되는 키워드용
    fuzzy: bool = True


BRANDS: tuple[Brand, ...] = (
    Brand(
        "네이버",
        ("naver",),
        (
            "naver.com",
            "naver.me",
            "navercorp.com",
            "navercloudcorp.com",
            "naverlabs.com",
            "naverfincorp.com",
            "naverz-corp.com",
        ),
    ),
    Brand(
        "카카오",
        ("kakao",),
        (
            "kakao.com",
            "kakaocorp.com",
            "kakaopay.com",
            "kakaobank.com",
            "kakaomobility.com",
            "kakaocloud.com",
            "kakaoenterprise.com",
            "kakaogames.com",
            "kakaoent.com",
            "kakaostyle.com",
            "kakaopaysec.com",
            "kakaopage.com",
            "kakaotalk.com",
            "kakaotalk.co.kr",
            "kakaoimpact.org",
            "kakaohealthcare.com",
            "kakaoinvestment.com",
            "kakaofriends-business.com",
        ),
    ),
    Brand("당근", ("daangn", "karrot"), ("daangn.com", "karrotmarket.com")),
    Brand("번개장터", ("bunjang",), ("bunjang.co.kr",)),
    Brand("중고나라", ("joongna", "joonggonara"), ("joongna.com",)),
    Brand(
        "토스",
        ("toss",),
        (
            "toss.im",
            "tossbank.com",
            "tosspayments.com",
            "tossinvest.com",
            "tossplace.com",
            "toss.tech",
        ),
    ),
    Brand(
        "쿠팡",
        ("coupang",),
        (
            "coupang.com",
            "coupangeats.com",
            "coupangplay.com",
            "aboutcoupang.com",
            "coupang.jobs",
        ),
    ),
    Brand("KB국민은행", ("kbstar",), ("kbstar.com",)),
    Brand(
        "신한",
        ("shinhan",),
        (
            "shinhan.com",
            "shinhancard.com",
            "shinhansec.com",
            "shinhanlife.co.kr",
            "shinhangroup.com",
            "shinhaninvest.com",
            "shinhanfund.com",
            "shinhanfundpartners.com",
            "shinhansavings.com",
            "shinhanpension.co.kr",
            "shinhanci.co.kr",
            "shinhands.co.kr",
            "shinhanez.co.kr",
            "shinhanrem.com",
            "shinhantrust.kr",
            "shinhanvc.com",
            "shinhanfoundation.or.kr",
        ),
    ),
    Brand("우리은행", ("wooribank",), ("wooribank.com",)),
    Brand("CJ대한통운", ("cjlogis",), ("cjlogistics.com",)),
    Brand("우체국", ("epost",), ("epost.go.kr", "epostbank.go.kr", "epost.kr")),
    Brand("하나은행", ("hanabank",), ("hanabank.com",)),
    Brand("NH농협", ("nonghyup", "nhbank"), ("nonghyup.com", "nhbank.com", "nonghyupmall.com")),
    Brand("KB국민카드", ("kbcard",), ("kbcard.com",)),
    Brand("삼성카드", ("samsungcard",), ("samsungcard.com",)),
    Brand("롯데글로벌로지스", ("lotteglogis",), ("lotteglogis.com",)),
    Brand("한진택배", ("hanjin",), ("hanjin.com", "hanjin.co.kr", "hanjinkal.co.kr")),
    Brand("국민건강보험", ("nhis",), ("nhis.or.kr",)),
    Brand("국세청 홈택스", ("hometax",), ("hometax.go.kr",)),
    Brand("정부24", ("gov24",), ("gov.kr",)),
    # 다른 브랜드의 철자 변형이나 비공식 도메인으로 잘못 걸리지 않게 넣은 진짜 사이트
    Brand("BC카드", ("bccard",), ("bccard.com",)),
    # 'ibk'만으로는 짧아 다른 이름과 겹침
    Brand("IBK기업은행", ("ibkbank",), ("ibk.co.kr",), fuzzy=False),
    Brand("넷플릭스", ("netflix",), ("netflix.com", "netflixtechblog.com")),
    Brand("애플", ("appleid", "icloud"), ("apple.com", "icloud.com"), fuzzy=False),
    Brand("현대카드", ("hyundaicard",), ("hyundaicard.com",)),
    # 철자 변형을 보지 않음: 롯데 계열사(lottemart 등)가 두 글자 차이
    Brand("롯데카드", ("lottecard",), ("lottecard.co.kr",), fuzzy=False),
    # 'logen'은 넣지 않음: login과 한 글자 차이라 로그인 주소가 모두 사칭으로 보임
    Brand("로젠택배", ("ilogen",), ("ilogen.com",), fuzzy=False),
    Brand("올리브영", ("oliveyoung",), ("oliveyoung.co.kr",)),
    Brand("LG U+", ("lguplus",), ("lguplus.com",)),
    # 'tworld'는 철자 변형을 보지 않음: world와 한 글자 차이
    Brand("SK텔레콤", ("sktelecom", "tworld"), ("sktelecom.com", "tworld.co.kr"), fuzzy=False),
    # 'police'는 넣지 않음: 다른 나라 경찰(met.police.uk)과 경찰 관련 사이트가 모두 사칭으로 보임
    # 수사기관 사칭 문자는 글 규칙(수사기관 사칭 + 링크)으로 잡음
    # 국제 소포 통관 미끼가 많음. Wikidata DHL(Q489815)의 공식 웹사이트(P856)가 https://www.dhl.com.
    # 키워드는 두지 않음: 'dhl'은 동행복권(dhlottery.co.kr)처럼 다른 도메인 안에도 들어 있음
    # 진짜 dhl.com 링크를 미끼 링크로 보지 않게 하려는 것이고, 가짜 DHL 통관 문자는 글 규칙으로 잡음
    Brand("DHL", (), ("dhl.com",), fuzzy=False),
    # 가상자산 거래소 (가짜 해외 로그인 알림이 많음)
    Brand("업비트", ("upbit",), ("upbit.com",)),
    Brand("빗썸", ("bithumb",), ("bithumb.com",)),
    Brand("코인원", ("coinone",), ("coinone.co.kr",)),
    # 계정 정지·저작권 경고, 가짜 할인몰, 표 양도 사기에 쓰임
    Brand("인스타그램", ("instagram",), ("instagram.com", "cdninstagram.com"), fuzzy=False),
    Brand("무신사", ("musinsa",), ("musinsa.com",)),
    Brand("멜론티켓", ("melonticket",), ("melon.com",)),
)
