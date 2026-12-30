"""사례 수집·청킹·검색. 네트워크와 실제 모델 없이 가짜 클라이언트와 HashEmbedder로 확인함"""

from datetime import date

from app import services
from app.ai.embedding import HashEmbedder
from app.cases.chunking import classify, split_chunks
from app.cases.korea_kr import ListItem, Release, parse_list, parse_view, view_url
from app.cases.store import ChunkHit, MemoryCaseStore, fingerprint
from app.checks import text as text_check
from app.jobs.collect_cases import collect, discover

RELEASE_TEXT = """금융위원회
보도자료
보도시점 2026.9.21.(월) 조간 배포 2026.9.18.(금) 16:00
담당 부서 금융위원회 금융안전과 책임자 과장 홍길동 (02-0000-0000)
1 선물배송, 과태료 등을 미끼로 접근하는 스미싱에 유의하세요!
□ (피해 유형) 추석에는 택배 배송과 과태료 미납을 사칭한 스미싱 문자가 늘어납니다.
◦ 문자 속 인터넷주소(URL)를 누르면 악성앱이 설치되어 휴대폰이 원격조종되고 개인정보가 빠져나갑니다.
□ (대응요령) 출처가 불명확한 링크는 절대 누르지 말고 공식 앱에서 직접 확인하세요.
2 가족을 사칭한 메신저피싱에 주의하세요!
□ (피해 유형) 사기범은 자녀를 사칭해 휴대폰 액정이 깨졌다며 메신저로 접근합니다.
◦ 엄마 명의로 문화상품권을 사 달라거나 신분증 사진과 계좌 비밀번호를 요구합니다.
3 중고거래 안전결제 사칭에 주의하세요!
□ (피해 유형) 중고거래 판매자가 직거래 대신 택배거래를 권하며 가짜 안전결제 링크를 보냅니다.
◦ 구매자가 물품대금을 보내면 수수료가 미납됐다며 추가 입금을 요구합니다.
"""


def test_classify_needs_two_scam_clues():
    assert classify("오늘 회의를 개최했습니다") is None
    assert classify("자녀를 사칭한 메신저피싱") == "impersonation"
    assert classify("중고거래 판매자가 가짜 안전결제 링크를 보냄") == "secondhand"


def test_split_chunks_keeps_case_paragraphs_and_drops_boilerplate():
    chunks = split_chunks(RELEASE_TEXT)
    types = [c.scam_type for c in chunks]
    assert types == ["phishing", "impersonation", "secondhand"]
    assert all("담당 부서" not in c.content for c in chunks)
    assert all(len(c.content) <= 700 for c in chunks)


def test_parse_view_reads_license_agency_date_and_files():
    page = """
    <div class="view_title"><h1>추석 명절 전후 보이스피싱 피해에 주의하세요!</h1></div>
    <div class="info"><span>2026.09.18</span></div>
    <a href="/common/download.do?fileId=111&amp;tblKey=GMN">내려받기</a>
    <a href="/common/download.do?fileId=111&amp;tblKey=GMN">내려받기</a>
    <p>이 자료는 금융위원회의 보도자료를 전재하여 제공함을 알려드립니다.</p>
    <img alt="공공누리 공공저작물 자유이용허락 1유형 출처표시">
    """
    title, agency, published, kogl1, files = parse_view(page)
    assert (title, agency, published, kogl1, files) == (
        "추석 명절 전후 보이스피싱 피해에 주의하세요!",
        "금융위원회",
        date(2026, 9, 18),
        True,
        ["111"],
    )
    assert parse_view(page.replace("공공누리", ""))[3] is False


def test_parse_list_takes_title_from_strong():
    page = (
        '<a href="/briefing/pressReleaseView.do?newsId=1&amp;pageIndex=1">'
        "<strong>스미싱 주의</strong><span>요약 ...</span></a>"
        '<a href="/briefing/pressReleaseView.do?newsId=2">인사 발령<br>내용</a>'
    )
    assert parse_list(page) == [ListItem("1", "스미싱 주의"), ListItem("2", "인사 발령")]


class FakeKoreaKr:
    def __init__(self, releases: dict[str, Release | None]) -> None:
        self.releases = releases
        self.fetched: list[str] = []

    def url_for(self, item_id: str) -> str:
        return view_url(item_id)

    def search(self, keyword: str, page: int = 1) -> list[ListItem]:
        if page > 1:
            return []
        return [ListItem("1", "스미싱 주의하세요"), ListItem("2", "예산안 확정"), ListItem("3", "메신저피싱 주의")]

    def fetch(self, news_id: str) -> Release | None:
        self.fetched.append(news_id)
        return self.releases.get(news_id)


def _release(news_id: str, text: str = RELEASE_TEXT) -> Release:
    return Release(news_id, view_url(news_id), f"보도자료 {news_id}", "금융위원회", date(2026, 9, 18), "KOGL-1", text)


def test_discover_keeps_only_scam_titles():
    found = discover(FakeKoreaKr({}), ("스미싱", "사칭"), pages=3)  # type: ignore[arg-type]
    assert [i.news_id for i in found] == ["1", "3"]


def test_collect_stores_once_and_skips_duplicates():
    store = MemoryCaseStore()
    client = FakeKoreaKr({"1": _release("1"), "3": _release("3")})  # 3은 1과 본문이 같음 (부처별 중복 게시)
    items = [ListItem("1", "a"), ListItem("3", "b")]

    stats = collect(client, store, HashEmbedder(), items)  # type: ignore[arg-type]
    assert stats["저장"] == 1 and stats["중복 본문"] == 1 and stats["청크"] == 3
    assert store.docs[0][0].source_name == "금융위원회 (정책브리핑)"
    assert store.docs[0][1] == fingerprint(RELEASE_TEXT)

    again = collect(client, store, HashEmbedder(), items)  # type: ignore[arg-type]
    assert again["이미 있음"] == 1 and again["중복 본문"] == 1
    assert client.fetched == ["1", "3", "3"]  # 이미 있는 URL은 다시 받지 않음


def _search_ready() -> MemoryCaseStore:
    store = MemoryCaseStore()
    collect(FakeKoreaKr({"1": _release("1")}), store, HashEmbedder(), [ListItem("1", "a")])  # type: ignore[arg-type]
    services.case_search = services.CaseSearch(store, HashEmbedder())
    return store


def test_case_search_returns_one_hit_per_document_with_excerpt():
    _search_ready()
    hits = services.case_search.search("자녀를 사칭해 휴대폰 액정이 깨졌다며 메신저로 상품권을 요구")
    assert len(hits) == 1  # 청크 3개가 모두 같은 문서
    assert hits[0].scam_type == "impersonation"
    assert hits[0].excerpt.startswith("2 가족을 사칭한")
    assert 0 < hits[0].similarity <= 1


def test_check_text_shows_similar_cases_without_scoring_them(client, monkeypatch):
    _search_ready()
    monkeypatch.setattr(text_check, "SIMILAR_CASE_DISPLAY_MIN", 0.0)
    text = "엄마 나 폰 액정 깨져서 이 번호로 연락해 상품권 좀 사줘"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["similar_cases"][0]["source"] == "금융위원회 (정책브리핑)"
    assert body["similar_cases"][0]["scam_type"] == "impersonation"
    assert body["similar_cases"][0]["excerpt"]
    services.cache.clear()
    services.case_search = services.CaseSearch()
    assert client.post("/v1/check/text", json={"text": text}).json()["score"] == body["score"]  # 사례는 점수 무관


def test_check_text_hides_cases_below_display_threshold(client, monkeypatch):
    _search_ready()
    monkeypatch.setattr(text_check, "SIMILAR_CASE_DISPLAY_MIN", 1.01)
    body = client.post("/v1/check/text", json={"text": "엄마 나 폰 액정 깨져서 이 번호로 연락해"}).json()
    assert body["similar_cases"] == []


def test_classify_ignores_trade_paragraphs_without_fraud_cues():
    assert classify("농산물 직거래 장터에서 판매자와 구매자가 만나 중고거래 플랫폼 표준을 논의했다") is None
    assert classify("중고거래 판매자가 가짜 안전결제 링크로 대금을 가로챈다") == "secondhand"


def test_similar_cases_hidden_when_risk_is_low(client, monkeypatch):
    _search_ready()
    monkeypatch.setattr(text_check, "SIMILAR_CASE_DISPLAY_MIN", 0.0)
    plain = client.post("/v1/check/text", json={"text": "택배 잘 받았어 고마워"}).json()
    assert plain["signals"] == [] and plain["similar_cases"] == []
    weak = client.post("/v1/check/text", json={"text": "엄마 나 폰 고쳤어"}).json()
    assert weak["risk"] == "low" and weak["similar_cases"] == []
    suspicious = client.post("/v1/check/text", json={"text": "엄마 나 폰 액정 깨져서 이 번호로 연락해"}).json()
    assert suspicious["risk"] != "low" and suspicious["similar_cases"]


class _FixedStore:
    """정해 둔 청크를 유사도 순서 그대로 돌려줌 (실제 DB에서 본 꼴을 흉내)"""

    def __init__(self, hits: list[ChunkHit]) -> None:
        self.hits = hits

    def search(self, embedding, k):
        return self.hits[:k]


def _hit(title: str, url: str, scam_type: str, content: str, sim: float) -> ChunkHit:
    return ChunkHit(title, "법제처 (찾기 쉬운 생활법령)", url, scam_type, content, sim)  # type: ignore[arg-type]


def test_case_search_drops_same_text_on_other_pages_and_cleans_bullets():
    """생활법령은 같은 본문을 주소만 다른 두 페이지에 싣음"""
    body = "□ 파밍(Pharming) 최신 피해사례\n○ 사기범이 ① 검찰을 사칭하며 접근"
    services.case_search = services.CaseSearch(
        _FixedStore(
            [
                _hit("파밍의 개념", "https://a/1", "impersonation", body, 0.57),
                _hit("파밍의 개념", "https://a/2", "impersonation", body, 0.57),
            ]
        ),
        HashEmbedder(),
    )
    hits = services.case_search.search("아무 말")
    assert len(hits) == 1
    assert hits[0].excerpt == "파밍(Pharming) 최신 피해사례 사기범이 검찰을 사칭하며 접근"


def test_case_titles_drop_bullets():
    services.case_search = services.CaseSearch(
        _FixedStore([_hit("인터넷 쇼핑 - □ 사고 접수", "https://a/1", "phishing", "본문", 0.6)]), HashEmbedder()
    )
    assert services.case_search.search("아무 말")[0].title == "인터넷 쇼핑 - 사고 접수"


def test_shown_cases_match_the_judged_scam_type_and_are_capped(client, monkeypatch):
    """가족 사칭에 '빗썸 오지급 스미싱' 같은 다른 유형의 사례를 붙이지 않음. 같은 유형이 더 아래에 있어도 찾음"""
    monkeypatch.setattr(text_check, "SIMILAR_CASE_DISPLAY_MIN", 0.0)
    services.case_search = services.CaseSearch(
        _FixedStore(
            [
                _hit("빗썸 오지급 스미싱", "https://p/1", "phishing", "보상 링크", 0.57),
                _hit("금융회사 손해배상", "https://p/2", "phishing", "손해배상", 0.55),
                _hit("중고거래 피해자", "https://s/1", "secondhand", "중고", 0.54),
                _hit("설 명절 보이스피싱 예방", "https://i/1", "impersonation", "가족 사칭 메신저", 0.53),
                _hit("메신저 피싱 경보", "https://i/2", "impersonation", "자녀 사칭 상품권", 0.52),
                _hit("기관 사칭", "https://i/3", "impersonation", "검찰 사칭", 0.51),
            ]
        ),
        HashEmbedder(),
    )
    body = client.post("/v1/check/text", json={"text": "엄마 나 폰 액정 깨져서 이 번호로 연락해 상품권 좀 사줘"}).json()
    assert body["risk"] != "low"
    assert [c["title"] for c in body["similar_cases"]] == ["설 명절 보이스피싱 예방", "메신저 피싱 경보"]


def test_no_cases_when_only_the_llm_found_it_suspicious(client, monkeypatch):
    """수법을 정하지 못한 '주의'(AI 판단만)는 어떤 사례가 맞는지 모르므로 붙이지 않음"""
    from app.ai.llm import LlmVerdict

    class Risky:
        def judge(self, *a):
            return LlmVerdict(True, "모르는 사람이 송금을 부탁합니다")

    monkeypatch.setattr(text_check, "SIMILAR_CASE_DISPLAY_MIN", 0.0)
    monkeypatch.setattr(services, "llm_judge", Risky())
    services.case_search = services.CaseSearch(
        _FixedStore([_hit("파밍의 개념", "https://a/1", "impersonation", "파밍", 0.57)]), HashEmbedder()
    )
    text = "저 지난번 모임 때 인사드린 사람인데요 사정이 생겨서 이 계좌로 송금 좀 해주실 수 있을까요"
    body = client.post("/v1/check/text", json={"text": text}).json()
    assert body["risk"] == "caution" and body["llm_used"]
    assert body["similar_cases"] == [] and body["signals"] == []  # 'AI 판단' 줄은 넣지 않음 (이유 문장이 이미 있음)
