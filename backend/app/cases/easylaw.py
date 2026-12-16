"""법제처 찾기 쉬운 생활법령(easylaw.go.kr)의 사기 관련 주제 수집.

- 저작권 정책: 생활법령은 "영리 목적의 이용을 포함하여 자유로운 활용이 보장"된다 (제3자 저작물 제외).
  https://www.easylaw.go.kr/CSP/csp0/introPolicy/getCopyright.do
- robots.txt는 일반 수집기에 이 경로를 허용한다. 요청 사이에 간격을 둔다.
- 본문은 정적 파일 /CSA/template/hwp/csm/{주제}/{a-b-c-d}/parsed/content.view.html 에 있다.
  번호 체계가 목차와 1:1로 맞지 않아, 목차의 범위 안에서 조합을 시도하고 없는 번호(404)는 건너뛴다.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from itertools import product

import httpx
from bs4 import BeautifulSoup

from app.cases.korea_kr import USER_AGENT, ListItem, Release

BASE = "https://www.easylaw.go.kr"
LICENSE = "EASYLAW-OPEN"  # 생활법령 자유이용 (영리 포함), 출처: 법제처
SITE = "찾기 쉬운 생활법령"
AGENCY = "법제처"
REQUEST_GAP_SECONDS = 1.0

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Topic:
    seq: int
    name: str


# 사기 사례·예방 내용이 있는 주제
TOPICS = (
    Topic(2850, "중고거래 피해자"),
    Topic(1592, "전자금융범죄"),
    Topic(835, "인터넷 쇼핑"),
)


def content_url(seq: int, code: str) -> str:
    return f"{BASE}/CSA/template/hwp/csm/{seq}/{code}/parsed/content.view.html"


def toc_url(seq: int) -> str:
    return f"{BASE}/CSP/csp1/lifeLawDetail/getLifeLawDetail.do?csmfldSeq={seq}&lang=ko"


def parse_toc(page_html: str) -> dict[tuple[int, int], int]:
    """목차 링크(itrfldNo, itritmNo, itrrlNo)에서 (편, 장) → 마지막 절 번호."""
    ranges: dict[tuple[int, int], int] = {}
    for f, i, r in re.findall(r"itrfldNo=(\d+)&(?:amp;)?itritmNo=(\d+)&(?:amp;)?itrrlNo=(\d+)", page_html):
        key = (int(f), int(i))
        ranges[key] = max(ranges.get(key, 0), int(r))
    return ranges


def candidate_codes(ranges: dict[tuple[int, int], int]) -> list[str]:
    codes: list[str] = []
    for (f, i), last in sorted(ranges.items()):
        codes.extend(f"{f}-{i}-{c}-{d}" for c, d in product(range(1, last + 1), repeat=2))
    return codes


def parse_content(page_html: str) -> tuple[str, str]:
    """(제목, 본문). 제목은 첫 번째 큰 제목 문단(plv1/plv2)이다."""
    soup = BeautifulSoup(page_html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    heading = soup.select_one("p.plv1, p.plv2")
    title = " ".join(heading.get_text(" ").split()) if heading else ""
    lines = [" ".join(p.get_text(" ").split()) for p in soup.find_all("p")]
    return title, "\n".join(line for line in lines if line)


class EasylawClient:
    def __init__(
        self,
        topics: tuple[Topic, ...] = TOPICS,
        http: httpx.Client | None = None,
        gap_seconds: float = REQUEST_GAP_SECONDS,
    ) -> None:
        self.topics = {t.seq: t for t in topics}
        self.http = http or httpx.Client(
            headers={"User-Agent": USER_AGENT}, timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True
        )
        self.gap = gap_seconds
        self._last = 0.0

    def _get(self, url: str) -> httpx.Response:
        wait = self.gap - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        try:
            return self.http.get(url)
        finally:
            self._last = time.monotonic()

    def url_for(self, item_id: str) -> str:
        seq, code = item_id.split("/")
        return content_url(int(seq), code)

    def items(self) -> list[ListItem]:
        """주제마다 목차를 읽어 시도할 본문 번호 목록을 만든다 (아직 존재 여부는 모름)."""
        found: list[ListItem] = []
        for topic in self.topics.values():
            resp = self._get(toc_url(topic.seq))
            resp.raise_for_status()
            found.extend(ListItem(f"{topic.seq}/{code}", topic.name) for code in candidate_codes(parse_toc(resp.text)))
        return found

    def fetch(self, item_id: str) -> Release | None:
        resp = self._get(self.url_for(item_id))
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        title, text = parse_content(resp.text)
        if len(text) < 200:
            return None
        topic = self.topics[int(item_id.split("/")[0])]
        return Release(
            news_id=item_id,
            url=self.url_for(item_id),
            title=f"{topic.name} - {title}" if title else topic.name,
            agency=AGENCY,
            published_at=None,
            license=LICENSE,
            text=text,
            site=SITE,
        )
