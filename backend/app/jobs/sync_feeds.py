"""피싱·악성 URL 피드를 받아 blocklist_url 테이블을 갱신함

    uv run python -m app.jobs.sync_feeds                 # URLHAUS_AUTH_KEY로 내려받기
    uv run python -m app.jobs.sync_feeds --file a.csv    # 받아 둔 파일로 갱신 (테스트용)

운영 VM의 cron이 하루 한 번 실행함 (deploy/crontab). 보관 기간이 지난 신고도 이때 지움
"""

import argparse
import logging
import sys
from pathlib import Path

from app.config import get_settings
from app.jobs import utf8_console
from app.lookups.feeds import fetch_urlhaus_recent, parse_urlhaus_csv
from app.stores.blocklist import open_postgres_store
from app.stores.reports import prune_reports
from app.stores.sightings import prune_sightings

PRUNE_AFTER_DAYS = 30

log = logging.getLogger("sync_feeds")


def main(argv: list[str] | None = None) -> int:
    utf8_console()
    parser = argparse.ArgumentParser(description="URLhaus 피드를 블랙리스트 DB에 반영한다")
    parser.add_argument("--file", type=Path, help="내려받는 대신 읽을 URLhaus recent.csv 파일")
    parser.add_argument("--include-offline", action="store_true", help="오프라인 URL도 넣는다")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # httpx INFO 로그는 요청 URL을 찍는데, URLhaus는 URL 경로에 Auth-Key가 들어가므로 끔
    logging.getLogger("httpx").setLevel(logging.WARNING)

    settings = get_settings()
    store = open_postgres_store(settings.database_url, timeout=10.0)
    if store is None:
        log.error("DATABASE_URL로 DB에 연결하지 못했습니다")
        return 1

    if args.file:
        text = args.file.read_text(encoding="utf-8")
    elif settings.urlhaus_auth_key:
        text = fetch_urlhaus_recent(settings.urlhaus_auth_key)
    else:
        log.error("URLHAUS_AUTH_KEY가 없습니다. https://auth.abuse.ch/ 에서 무료로 발급받으세요")
        return 1

    entries = parse_urlhaus_csv(text, include_offline=args.include_offline)
    upserted = store.upsert(entries)
    pruned = store.prune(PRUNE_AFTER_DAYS)
    prefixes = len(store.host_prefixes())
    log.info("URLhaus %d건 반영, 오래된 항목 %d건 삭제, 호스트 prefix %d개", upserted, pruned, prefixes)
    removed = prune_reports(store.pool)
    log.info("보관 기간이 지난 신고 삭제: 오탐·미탐 %(feedback)d건, 번호 신고 %(votes)d표", removed)
    log.info("7일 지난 검사 결과 집계 삭제: %d건", prune_sightings(store.pool))
    store.pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
