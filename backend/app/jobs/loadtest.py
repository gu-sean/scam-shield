"""간단한 부하 테스트: 동시 사용자 N명이 텍스트·URL 검사를 섞어 보내고 응답 시간 분포를 낸다.

동시 100명에서의 응답 시간을 k6 없이 잰다. 한 컴퓨터(IP 하나)에서 보내므로
서버를 띄울 때 IP 한도를 풀어야 한다. LLM 키는 비워 무료 한도를 쓰지 않는다 (규칙·DB 경로만 잰다).

    # 서버 (다른 창)
    $env:RATE_LIMIT_IP_PER_MINUTE=100000; $env:RATE_LIMIT_IP_PER_DAY=1000000
    $env:LLM_BASE_URL=""; $env:LLM2_BASE_URL=""; $env:GROQ_API_KEY=""; $env:GEMINI_API_KEY=""
    $env:SAFE_BROWSING_API_KEY=""; $env:DOMAIN_AGE_LOOKUP="false"
    uv run uvicorn app.main:app --port 8000

    uv run python -m app.jobs.loadtest --users 100 --requests 10
"""

from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import time
import uuid
from collections import Counter

import httpx

from app.jobs import utf8_console

TEXTS = [
    "엄마 나 폰 고장나서 이 번호로 연락해 급하게 50만원만 보내줘",
    "[CJ대한통운] 주소 불일치로 반송 예정입니다 주소 수정 cj-address.top",
    "택배로만 거래해요 선입금 해주시면 바로 보내드려요 카톡 아이디 sell0912",
    "오늘 저녁 7시에 강남역에서 봐요",
    "[신한카드] 12/05 스타벅스 6,500원 승인",
]
WORDS = ["오늘", "내일", "확인", "부탁", "감사", "지금", "연락", "주말", "사진", "문의", "가능", "시간"]
URLS = ["https://naevr-login.com/a", "https://www.naver.com", "https://kakao-secure.info", "https://example.org"]


async def user(
    client: httpx.AsyncClient,
    n: int,
    text_ratio: float,
    think: float,
    unique: bool,
    latencies: dict[str, list[float]],
    status: Counter,
) -> None:
    headers = {"X-Install-Id": uuid.uuid4().hex}
    for _ in range(n):
        if think:
            await asyncio.sleep(random.uniform(0, 2 * think))  # 사람이 다음 검사까지 쉬는 시간
        if random.random() < text_ratio:
            text = random.choice(TEXTS)
            if unique:  # 같은 문장은 캐시가 답하므로, 임베딩·검색까지 재려면 매번 다르게 만든다
                text += " " + " ".join(random.choices(WORDS, k=3))
            path, body = "/v1/check/text", {"text": text}
        else:
            path, body = "/v1/check/url", {"url": random.choice(URLS)}
        start = time.perf_counter()
        try:
            r = await client.post(path, json=body, headers=headers)
            status[r.status_code] += 1
        except httpx.HTTPError as exc:
            status[type(exc).__name__] += 1
            continue
        latencies[path].append((time.perf_counter() - start) * 1000)


def pct(values: list[float], p: float) -> float:
    return statistics.quantiles(values, n=100)[int(p) - 1] if len(values) > 1 else (values[0] if values else 0.0)


async def main_async(base: str, users: int, requests: int, text_ratio: float, think: float, unique: bool) -> None:
    latencies: dict[str, list[float]] = {"/v1/check/text": [], "/v1/check/url": []}
    status: Counter = Counter()
    limits = httpx.Limits(max_connections=users, max_keepalive_connections=users)
    async with httpx.AsyncClient(base_url=base, timeout=30, limits=limits) as client:
        await client.get("/health")
        start = time.perf_counter()
        await asyncio.gather(
            *(user(client, requests, text_ratio, think, unique, latencies, status) for _ in range(users))
        )
        elapsed = time.perf_counter() - start
    total = sum(status.values())
    print(f"동시 사용자 {users}명 × {requests}건 = {total}건, {elapsed:.1f}초, 처리량 {total / elapsed:.0f}건/초")
    print(f"상태 코드: {dict(status)}")
    for path, values in latencies.items():
        if values:
            print(
                f"{path:16} {len(values):5}건  p50 {pct(values, 50):6.0f}ms  p95 {pct(values, 95):6.0f}ms"
                f"  p99 {pct(values, 99):6.0f}ms  최대 {max(values):6.0f}ms"
            )


def main() -> None:
    utf8_console()
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--users", type=int, default=100)
    parser.add_argument("--requests", type=int, default=10, help="사용자 한 명이 보내는 요청 수")
    parser.add_argument("--text-ratio", type=float, default=0.5, help="텍스트 검사 비율 (나머지는 URL 검사)")
    parser.add_argument("--think", type=float, default=0.0, help="요청 사이 평균 쉬는 시간(초). 0이면 쉬지 않고 보낸다")
    parser.add_argument("--unique", action="store_true", help="텍스트마다 낱말을 덧붙여 캐시를 피한다")
    args = parser.parse_args()
    asyncio.run(main_async(args.base, args.users, args.requests, args.text_ratio, args.think, args.unique))


if __name__ == "__main__":
    main()
