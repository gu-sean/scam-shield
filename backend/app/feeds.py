"""외부 위협 피드 내려받기와 파싱.

URLhaus (abuse.ch)
- 악성코드 유포 URL 목록이다. 피싱 목록이 아니다 (피싱은 Safe Browsing으로 잡는다).
- 비영리 목적은 무료. 상업적 사용은 Spamhaus 유료 구독이 필요할 수 있다 (abuse.ch 이용약관 4.1).
- 인증키는 헤더가 아니라 다운로드 URL 경로에 넣는다.
- 덤프는 5분마다 갱신되며 그보다 자주 받지 않는다. 이 프로젝트는 하루 한 번 받는다.

OpenPhish 커뮤니티 피드는 이용약관이 개인 용도만 허용하고 탐지·고객 보호·제3자 제공을
금지하므로 사용하지 않는다.
"""

import csv
import io

import httpx

from app.blocklist import Entry

URLHAUS_RECENT = "https://urlhaus-api.abuse.ch/v2/files/exports/{key}/recent.csv"
# recent.csv 헤더를 찾지 못했을 때 쓰는 기본 열 순서
_URLHAUS_DEFAULT_COLUMNS = [
    "id",
    "dateadded",
    "url",
    "url_status",
    "last_online",
    "threat",
    "tags",
    "urlhaus_link",
    "reporter",
]


def fetch_urlhaus_recent(auth_key: str, http: httpx.Client | None = None) -> str:
    client = http or httpx.Client(timeout=60.0)
    res = client.get(URLHAUS_RECENT.format(key=auth_key))
    res.raise_for_status()
    return res.text


def parse_urlhaus_csv(text: str, include_offline: bool = False) -> list[Entry]:
    """'#'로 시작하는 주석 줄 중 열 이름 줄을 헤더로 쓴다. 기본은 현재 온라인인 URL만 담는다."""
    columns = _URLHAUS_DEFAULT_COLUMNS
    data_lines: list[str] = []
    for line in text.splitlines():
        if line.startswith("#"):
            header = [c.strip() for c in line.lstrip("# ").split(",")]
            if "url" in header:
                columns = header
            continue
        if line.strip():
            data_lines.append(line)

    url_idx = columns.index("url")
    status_idx = columns.index("url_status") if "url_status" in columns else None

    entries: list[Entry] = []
    for row in csv.reader(io.StringIO("\n".join(data_lines))):
        if len(row) <= url_idx:
            continue
        url = row[url_idx].strip()
        if not url.startswith(("http://", "https://")):
            continue
        if status_idx is not None and not include_offline and len(row) > status_idx:
            if row[status_idx].strip().lower() != "online":
                continue
        entries.append(Entry(url=url, source="urlhaus"))
    return entries
