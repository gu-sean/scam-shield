"""대한민국 정책브리핑(korea.kr) 보도자료 수집.

- 정부 부처 보도자료를 전재한 곳으로, 텍스트는 공공누리 제1유형(출처표시)이다. 페이지마다 표시를 확인한다.
- 본문은 문서 뷰어가 암호화해 보여주므로, 첨부된 PDF 원문에서 텍스트를 뽑는다.
- robots.txt는 일반 수집기에 보도자료 경로를 허용한다. 요청 사이에 간격을 둔다.
"""

from __future__ import annotations

import html
import io
import logging
import re
import time
from dataclasses import dataclass
from datetime import date

import httpx

BASE = "https://www.korea.kr"
LIST_URL = f"{BASE}/briefing/pressReleaseList.do"
VIEW_URL = f"{BASE}/briefing/pressReleaseView.do"
DOWNLOAD_URL = f"{BASE}/common/download.do"
USER_AGENT = "ScamShieldCaseCollector/0.1 (scam-prevention research; respects robots.txt)"
LICENSE_KOGL1 = "KOGL-1"  # 공공누리 제1유형: 출처표시
SOURCE_SITE = "정책브리핑"
REQUEST_GAP_SECONDS = 1.0

# 제목에 이 단어가 없으면 사기 사례 문서가 아니라고 본다 (인사, 예산 등 제외)
RELEVANT_TITLE = re.compile(r"피싱|스미싱|사기|사칭|불법스팸|큐싱")

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class ListItem:
    news_id: str
    title: str


@dataclass(frozen=True)
class Release:
    news_id: str
    url: str
    title: str
    agency: str  # 원 보도 기관 (예: 금융위원회)
    published_at: date | None
    license: str
    text: str
    site: str = SOURCE_SITE  # 화면에 "기관 (사이트)"로 표시


def _strip_tags(fragment: str) -> str:
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", fragment))).strip()


def view_url(news_id: str) -> str:
    return f"{VIEW_URL}?newsId={news_id}"


def parse_list(page_html: str) -> list[ListItem]:
    """목록 링크 안에는 제목과 요약이 함께 있다. 제목은 <strong> 또는 첫 줄이다."""
    items: dict[str, ListItem] = {}
    for news_id, inner in re.findall(r"pressReleaseView\.do\?newsId=(\d+)[^>]*>(.*?)</a>", page_html, re.S):
        strong = re.search(r"<strong[^>]*>(.*?)</strong>", inner, re.S)
        title = _strip_tags(strong.group(1) if strong else inner.split("<br")[0])
        if news_id not in items and title:
            items[news_id] = ListItem(news_id, title)
    return list(items.values())


def parse_view(page_html: str) -> tuple[str, str, date | None, bool, list[str]]:
    """(제목, 기관, 날짜, 공공누리 1유형 여부, 첨부 fileId 목록)"""
    title_m = re.search(r'class="view_title">\s*<h1>(.*?)</h1>', page_html, re.S)
    title = _strip_tags(title_m.group(1)) if title_m else ""
    agency_m = re.search(r"([가-힣·]+)의 보도자료를 전재", page_html)
    date_m = re.search(r'class="info">\s*<span>(\d{4})\.(\d{2})\.(\d{2})</span>', page_html)
    published = date(*map(int, date_m.groups())) if date_m else None
    kogl1 = "공공누리" in page_html and re.search(r"제?\s*1\s*유형", page_html) is not None
    file_ids = list(dict.fromkeys(re.findall(r"download\.do\?fileId=(\d+)&(?:amp;)?tblKey=GMN", page_html)))
    return title, agency_m.group(1) if agency_m else "", published, kogl1, file_ids


def pdf_text(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)


class KoreaKrClient:
    def __init__(self, http: httpx.Client | None = None, gap_seconds: float = REQUEST_GAP_SECONDS) -> None:
        self.http = http or httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True
        )
        self.gap = gap_seconds
        self._last = 0.0

    def _get(self, url: str, params: dict[str, str] | None = None) -> httpx.Response:
        wait = self.gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            resp = self.http.get(url, params=params)
        finally:
            self._last = time.monotonic()
        resp.raise_for_status()
        return resp

    def url_for(self, item_id: str) -> str:
        return view_url(item_id)

    def search(self, keyword: str, page: int = 1) -> list[ListItem]:
        resp = self._get(LIST_URL, {"srchWord": keyword, "pageIndex": str(page)})
        return parse_list(resp.text)

    def fetch(self, news_id: str) -> Release | None:
        """1유형 표시가 없거나 PDF 원문이 없으면 None (저장하지 않는다)."""
        page = self._get(VIEW_URL, {"newsId": news_id}).text
        title, agency, published, kogl1, file_ids = parse_view(page)
        if not kogl1:
            log.info("공공누리 제1유형 표시가 없어 건너뜀: %s", news_id)
            return None
        for file_id in file_ids:
            data = self._get(DOWNLOAD_URL, {"fileId": file_id, "tblKey": "GMN"}).content
            if data[:5] == b"%PDF-":
                text = pdf_text(data)
                if len(text.strip()) >= 200:
                    return Release(news_id, view_url(news_id), title, agency, published, LICENSE_KOGL1, text)
        log.info("PDF 원문이 없어 건너뜀: %s", news_id)
        return None
