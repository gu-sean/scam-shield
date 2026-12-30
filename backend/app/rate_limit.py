"""요청량 제한: 설치 ID 기준과 접속 IP 기준을 함께 적용

설치 ID는 확장이 만드는 값이라, 요청마다 새 ID를 지어내면 설치 기준 제한만으로는 막지 못함
그래서 IP마다 더 넉넉한 한도를 하나 더 둠. 서버 한 대 기준 메모리 구현이며,
여러 대로 늘리면 DB나 Redis로 옮김
"""

import ipaddress
import threading
import time
from collections import defaultdict, deque
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status

from app.config import Settings, get_settings

SettingsDep = Annotated[Settings, Depends(get_settings)]

DAY = 86_400
SWEEP_EVERY = 1_000  # 이만큼 검사할 때마다 하루 넘게 요청이 없던 키를 지움 (지어낸 ID가 메모리에 쌓이지 않게)


class RateLimiter:
    """키마다 최근 1분·하루 요청 시각을 따로 담아, 검사 한 번이 쌓인 요청 수와 상관없이 짧게 끝나게 함

    FastAPI는 동기 의존성을 스레드 풀에서 돌리므로 여러 스레드가 동시에 부름. 잠금 하나로 감쌈
    (없으면 부하에서 "deque mutated during iteration"으로 500이 났음)
    """

    def __init__(self) -> None:
        self._minute: dict[str, deque[float]] = defaultdict(deque)
        self._day: dict[str, deque[float]] = defaultdict(deque)
        self._checks = 0
        self._lock = threading.Lock()

    def check(self, key: str, per_minute: int, per_day: int, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            self._checks += 1
            if self._checks % SWEEP_EVERY == 0:
                self._sweep(now)
            minute, day = self._minute[key], self._day[key]
            while minute and now - minute[0] > 60:
                minute.popleft()
            while day and now - day[0] > DAY:
                day.popleft()
            if len(minute) >= per_minute or len(day) >= per_day:
                return False
            minute.append(now)
            day.append(now)
            return True

    def day_full(self, key: str, per_day: int) -> bool:
        """막힌 까닭이 하루 한도인지 (1분만 기다려서는 풀리지 않음)"""
        with self._lock:
            return len(self._day.get(key, ())) >= per_day

    def sweep(self, now: float) -> None:
        with self._lock:
            self._sweep(now)

    def _sweep(self, now: float) -> None:
        stale = [k for k, hits in self._day.items() if not hits or now - hits[-1] > DAY]
        for k in stale:
            del self._day[k]
            self._minute.pop(k, None)

    def __len__(self) -> int:
        return len(self._day)

    def reset(self) -> None:
        with self._lock:
            self._minute.clear()
            self._day.clear()
            self._checks = 0


limiter = RateLimiter()

TOO_MANY = "한꺼번에 너무 많이 검사했습니다. 1분 뒤에 다시 시도하세요."
DAY_FULL = "하루에 검사할 수 있는 횟수를 넘었습니다. 내일 다시 시도하세요."


def _allow(key: str, per_minute: int, per_day: int) -> None:
    if not limiter.check(key, per_minute, per_day):
        detail = DAY_FULL if limiter.day_full(key, per_day) else TOO_MANY
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, detail)


def ip_key(client_ip: str) -> str:
    """IPv6는 한 집·한 휴대폰이 /64 대역을 통째로 받아 주소를 마음대로 바꿀 수 있으므로 대역으로 셈"""
    try:
        ip = ipaddress.ip_address(client_ip)
    except ValueError:
        return client_ip
    if ip.version == 4:
        return client_ip
    return str(ip.ipv4_mapped or ipaddress.ip_network(f"{ip}/64", strict=False))


def require_install_id(
    x_install_id: Annotated[str, Header(min_length=8, max_length=64)],
    request: Request,
    settings: SettingsDep,
) -> str:
    client_ip = request.client.host if request.client else "unknown"
    # IP 한도를 먼저 봄: 막힌 IP가 지어낸 설치 ID로 설치별 기록을 늘리지 못하게
    _allow(f"ip:{ip_key(client_ip)}", settings.rate_limit_ip_per_minute, settings.rate_limit_ip_per_day)
    _allow(f"install:{x_install_id}", settings.rate_limit_per_minute, settings.rate_limit_per_day)
    return x_install_id


InstallId = Annotated[str, Depends(require_install_id)]
