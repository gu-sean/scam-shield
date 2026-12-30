"""사기 사례 문서를 모아 청킹·임베딩해 DB에 넣음

출처
- korea: 정책브리핑 보도자료 (공공누리 제1유형). 금융위·경찰청 등의 사기 경보
- easylaw: 법제처 찾기 쉬운 생활법령 (영리 포함 자유이용). 중고거래·전자금융범죄·인터넷 쇼핑 주제

    uv run python -m app.jobs.collect_cases                  # 두 출처 모두, 보도자료는 키워드별 최근 3쪽
    uv run python -m app.jobs.collect_cases --source easylaw # 생활법령만
    uv run python -m app.jobs.collect_cases --pages 10       # 보도자료를 더 과거까지
    uv run python -m app.jobs.collect_cases --dry-run        # 저장 없이 대상 목록과 청크만 확인

이미 저장한 문서(같은 URL 또는 같은 본문)는 건너뛰므로 여러 번 돌려도 됨
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from typing import Protocol

from app.ai.embedding import BgeM3Embedder, Embedder
from app.cases.chunking import split_chunks
from app.cases.easylaw import EasylawClient
from app.cases.korea_kr import RELEVANT_TITLE, KoreaKrClient, ListItem, Release
from app.cases.store import CaseDoc, CaseStore, PostgresCaseStore, fingerprint
from app.config import get_settings
from app.jobs import utf8_console
from app.stores.db import open_pool

SEARCH_KEYWORDS = (
    "스미싱",
    "메신저피싱",
    "보이스피싱",
    "사칭",
    "피싱",
    "문자사기",
    "중고거래",
    "안전결제",
    "인터넷 사기",
)

log = logging.getLogger("collect_cases")


class SourceClient(Protocol):
    def url_for(self, item_id: str) -> str: ...

    def fetch(self, item_id: str) -> Release | None: ...


def discover(client: KoreaKrClient, keywords: tuple[str, ...], pages: int) -> list[ListItem]:
    found: dict[str, ListItem] = {}
    for keyword in keywords:
        for page in range(1, pages + 1):
            items = client.search(keyword, page)
            hits = [i for i in items if RELEVANT_TITLE.search(i.title)]
            for item in hits:
                found.setdefault(item.news_id, item)
            if not hits:  # 이 키워드로는 더 이상 관련 글이 없음
                break
    return list(found.values())


def collect(
    client: SourceClient, store: CaseStore | None, embedder: Embedder | None, items: list[ListItem]
) -> Counter[str]:
    stats: Counter[str] = Counter()
    for item in items:
        url = client.url_for(item.news_id)
        if store and store.has_url(url):
            stats["이미 있음"] += 1
            continue
        try:
            release = client.fetch(item.news_id)
        except Exception as exc:  # 한 건 실패로 전체를 멈추지 않음
            log.warning("가져오기 실패 %s: %s", item.news_id, exc)
            stats["실패"] += 1
            continue
        if release is None:
            stats["없음·조건 미충족"] += 1
            continue
        fp = fingerprint(release.text)
        if store and store.has_fingerprint(fp):
            stats["중복 본문"] += 1
            continue
        chunks = split_chunks(release.text)
        if not chunks:
            stats["사례 문단 없음"] += 1
            continue
        types = Counter(c.scam_type for c in chunks)
        doc = CaseDoc(
            title=release.title,
            source_name=f"{release.agency} ({release.site})" if release.agency else release.site,
            source_url=release.url,
            license=release.license,
            published_at=release.published_at,
            scam_type=types.most_common(1)[0][0],
        )
        log.info("%s | %s | 청크 %d %s", release.published_at, release.title[:50], len(chunks), dict(types))
        if store is None or embedder is None:
            stats["확인만"] += 1
            continue
        store.add(doc, fp, chunks, embedder.embed([c.content for c in chunks]))
        stats["저장"] += 1
        stats["청크"] += len(chunks)
    return stats


def main(argv: list[str] | None = None) -> int:
    utf8_console()
    parser = argparse.ArgumentParser(description="사기 사례 문서를 수집해 임베딩한다")
    parser.add_argument("--source", choices=["all", "korea", "easylaw"], default="all", help="수집할 출처")
    parser.add_argument("--pages", type=int, default=3, help="보도자료 키워드마다 볼 목록 쪽 수 (쪽당 약 20건)")
    parser.add_argument("--limit", type=int, default=0, help="출처마다 처리할 문서 수 상한 (0 = 제한 없음)")
    parser.add_argument("--dry-run", action="store_true", help="DB에 쓰지 않고 대상과 청크만 출력")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    store: CaseStore | None = None
    embedder: Embedder | None = None
    if not args.dry_run:
        pool = open_pool(get_settings().database_url, "collect_cases")
        if pool is None:
            log.error("DB에 연결할 수 없습니다 (DATABASE_URL 확인)")
            return 1
        store = PostgresCaseStore(pool)
        embedder = BgeM3Embedder()

    sources: list[tuple[str, SourceClient, list[ListItem]]] = []
    if args.source in ("all", "korea"):
        korea = KoreaKrClient()
        sources.append(("정책브리핑", korea, discover(korea, SEARCH_KEYWORDS, args.pages)))
    if args.source in ("all", "easylaw"):
        easylaw = EasylawClient()
        sources.append(("생활법령", easylaw, easylaw.items()))

    for name, client, items in sources:
        if args.limit:
            items = items[: args.limit]
        log.info("[%s] 대상 %d건", name, len(items))
        stats = collect(client, store, embedder, items)
        log.info("[%s] 결과: %s", name, dict(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
