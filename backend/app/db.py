"""Postgres 연결 풀. 연결에 실패하면 None을 돌려 호출한 쪽이 메모리 구현으로 계속 동작하게 한다."""

import logging

from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)


def open_pool(database_url: str, name: str, timeout: float = 3.0, max_size: int = 5) -> ConnectionPool | None:
    if not database_url:
        return None
    pool = ConnectionPool(database_url, min_size=1, max_size=max_size, open=False, name=name)
    try:
        pool.open(wait=True, timeout=timeout)
    except Exception as exc:  # 연결 실패 사유는 다양하다: 주소, 인증, 네트워크
        log.warning("DB(%s)에 연결하지 못했습니다: %s", name, exc)
        pool.close()
        return None
    return pool
