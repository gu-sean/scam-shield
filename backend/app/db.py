"""Postgres 연결 풀. 연결에 실패하면 None을 돌려 호출한 쪽이 메모리 구현으로 계속 동작하게 함

켜진 뒤 DB가 멈추면 검사 하나가 풀 기본값(30초)을 기다리지 않게 짧게 포기하고,
DB가 다시 켜지면 끊긴 연결을 버리고 새로 이음 (check)
"""

import logging

from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)


def open_pool(database_url: str, name: str, timeout: float = 3.0, max_size: int = 5) -> ConnectionPool | None:
    if not database_url:
        return None
    pool = ConnectionPool(
        database_url,
        min_size=1,
        max_size=max_size,
        open=False,
        name=name,
        timeout=timeout,
        check=ConnectionPool.check_connection,
    )
    try:
        pool.open(wait=True, timeout=timeout)
    except Exception as exc:  # 연결 실패 사유는 다양함: 주소, 인증, 네트워크
        log.warning("DB(%s)에 연결하지 못했습니다: %s", name, exc)
        pool.close()
        return None
    return pool
