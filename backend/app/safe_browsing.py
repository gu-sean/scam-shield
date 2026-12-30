"""Google Safe Browsing Lookup API (v4 threatMatches:find)

이용 조건 (https://developers.google.com/safe-browsing/v4/usage-limits)
- 비상업용만 무료. 수익화하면 Web Risk로 바꿔야 함
- 경고는 '의심', '가능성' 같은 표현을 써야 하고, "Advisory provided by Google" 출처와 링크를 붙임
- 경고는 응답의 cacheDuration이 지나기 전까지만 보여줄 수 있음 → 결과 캐시 수명을 그보다 짧게 둠

개인정보: Lookup API는 URL 전체를 Google로 보냄. 그래서 로컬 규칙이나 블랙리스트 prefix에
걸린 URL만 조회하고, 사용자가 방문한 모든 URL을 보내지 않음
"""

import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

ENDPOINT = "https://safebrowsing.googleapis.com/v4/threatMatches:find"
ADVISORY_URL = "https://developers.google.com/safe-browsing/v4/advisory"
ATTRIBUTION = "Advisory provided by Google"
THREAT_TYPES = ["MALWARE", "SOCIAL_ENGINEERING", "UNWANTED_SOFTWARE", "POTENTIALLY_HARMFUL_APPLICATION"]
MAX_URLS_PER_REQUEST = 500

# 위협 종류별 안내 문구와 '더 알아보기' 링크 (이용 조건에서 요구)
THREAT_INFO: dict[str, tuple[str, str]] = {
    "SOCIAL_ENGINEERING": (
        "Google 세이프 브라우징에서 사기(피싱) 사이트로 의심되는 주소입니다",
        "https://www.antiphishing.org",
    ),
    "MALWARE": (
        "Google 세이프 브라우징에서 악성 소프트웨어를 퍼뜨릴 수 있는 사이트로 의심되는 주소입니다",
        "https://developers.google.com/search/docs/monitor-debug/security/malware",
    ),
    "UNWANTED_SOFTWARE": (
        "Google 세이프 브라우징에서 원치 않는 프로그램을 설치할 수 있는 사이트로 의심되는 주소입니다",
        "https://www.google.com/about/unwanted-software-policy.html",
    ),
    "POTENTIALLY_HARMFUL_APPLICATION": (
        "Google 세이프 브라우징에서 유해한 앱을 퍼뜨릴 수 있는 사이트로 의심되는 주소입니다",
        "https://developers.google.com/search/docs/monitor-debug/security/malware",
    ),
}


@dataclass(frozen=True)
class SafeBrowsingMatch:
    threat_type: str
    cache_seconds: float

    @property
    def message(self) -> str:
        return THREAT_INFO.get(self.threat_type, THREAT_INFO["MALWARE"])[0]

    @property
    def learn_more_url(self) -> str:
        return THREAT_INFO.get(self.threat_type, THREAT_INFO["MALWARE"])[1]


def _parse_duration(value: str | None) -> float:
    try:
        return float((value or "300s").rstrip("s"))
    except ValueError:
        return 300.0


class SafeBrowsingClient:
    def __init__(self, api_key: str, http: httpx.Client | None = None, client_version: str = "0.1.0") -> None:
        self.api_key = api_key
        self.http = http or httpx.Client(timeout=3.0)
        self.client_version = client_version

    def lookup(self, urls: list[str]) -> dict[str, SafeBrowsingMatch]:
        """일치한 URL만 담아 돌려줌. API 오류가 나면 빈 결과로 넘어감 (다른 신호로 계속 판정)"""
        urls = list(dict.fromkeys(urls))[:MAX_URLS_PER_REQUEST]
        if not urls:
            return {}
        body = {
            "client": {"clientId": "scam-shield", "clientVersion": self.client_version},
            "threatInfo": {
                "threatTypes": THREAT_TYPES,
                "platformTypes": ["ANY_PLATFORM"],
                "threatEntryTypes": ["URL"],
                "threatEntries": [{"url": u} for u in urls],
            },
        }
        try:
            res = self.http.post(ENDPOINT, params={"key": self.api_key}, json=body)
            res.raise_for_status()
            data = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            # httpx 오류 문구에는 주소가 통째로 들어 있고, 그 안에 API 키(?key=…)가 있음. 문구를 남기지 않음
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else ""
            log.warning("Safe Browsing 조회 실패: %s %s", type(exc).__name__, status)
            return {}

        found: dict[str, SafeBrowsingMatch] = {}
        for m in data.get("matches", []):
            url = m.get("threat", {}).get("url")
            if url in urls and url not in found:
                found[url] = SafeBrowsingMatch(m.get("threatType", "MALWARE"), _parse_duration(m.get("cacheDuration")))
        return found
