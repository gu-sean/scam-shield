"""판정에 쓰는 저장소와 외부 연동.

- blocklist: URLhaus 피드 + 사용자 신고 (Postgres blocklist_url, DB가 없으면 메모리)
- safe_browsing: Google Safe Browsing Lookup (API 키가 있을 때만)
- case_search: bge-m3 임베딩 + pgvector 유사 사례 검색 (DB의 case_chunk, 모델·DB가 없으면 빈 결과)
- domain_age: RDAP 도메인 생성일 조회 (DOMAIN_AGE_LOOKUP=false면 끔)
- cert_age: 등록일을 모르는 도메인의 인증서 첫 발급일 (crt.sh, CERT_AGE_LOOKUP=false면 끔)
- sightings: 위험하다고 나온 글 속 번호의 7일 집계 (Postgres identifier_sighting, DB가 없으면 메모리)
- malware_bazaar: 파일 해시 조회 (URLHAUS_AUTH_KEY가 있을 때만)
- llm_judge: OpenAI 호환 → Groq → Gemini 순 (app.ai.llm, 키가 없으면 판정하지 않음)
- cache: URL·텍스트 판정과 위험 URL prefix 목록의 메모리 캐시

서버 시작 시 app.main의 lifespan이 설정을 보고 실제 구현으로 바꿔 끼움
"""

import hashlib
import re
import time
from dataclasses import dataclass
from typing import Any

from app.ai.embedding import Embedder
from app.ai.llm import Judge, NoJudge
from app.cases.store import CaseStore
from app.lookups.cert_age import CertAge
from app.lookups.domain_age import RdapDomainAge
from app.lookups.malware_bazaar import MalwareBazaar
from app.lookups.safe_browsing import SafeBrowsingClient
from app.stores.blocklist import BlocklistStore, MemoryBlocklistStore
from app.stores.reports import MemoryReportStore, ReportStore
from app.stores.sightings import MemorySightingStore, SightingStore


@dataclass(frozen=True)
class CaseHit:
    title: str
    source: str
    url: str
    similarity: float
    scam_type: str
    excerpt: str


EXCERPT_CHARS = 160
# 원문(보도자료·생활법령)의 목록 기호. 발췌문에 그대로 두면 "□ 파밍 ○ 사기범이 ①…"처럼 읽기 어려움
_BULLETS = re.compile(r"[□■○●◦◎◇◆▶▷►•※☞①②③④⑤⑥⑦⑧⑨⑩]+")


class CaseSearch:
    """마스킹한 메시지와 가장 비슷한 사례 청크를 찾아, 문서당 하나씩 유사도 순으로 돌려줌"""

    def __init__(self, store: CaseStore | None = None, embedder: Embedder | None = None) -> None:
        self.store = store
        self.embedder = embedder

    def search(self, masked_text: str, k: int = 3) -> list[CaseHit]:
        if self.store is None or self.embedder is None:
            return []
        chunks = self.store.search(self.embedder.embed([masked_text])[0], k * 4)
        best: dict[str, CaseHit] = {}
        seen_text: set[str] = set()
        for c in chunks:  # 유사도 내림차순이므로 문서마다 처음 나온 청크가 가장 비슷함
            excerpt = " ".join(_BULLETS.sub(" ", c.content).split())
            # 생활법령은 같은 본문을 여러 페이지(주소)에 싣음. 주소가 달라도 본문이 같으면 한 번만
            if c.url in best or excerpt in seen_text:
                continue
            seen_text.add(excerpt)
            if len(excerpt) > EXCERPT_CHARS:
                excerpt = excerpt[:EXCERPT_CHARS].rstrip() + "…"
            title = " ".join(_BULLETS.sub(" ", c.title).split())  # "인터넷 쇼핑 - □ 사고 접수"
            best[c.url] = CaseHit(title, c.source, c.url, round(c.similarity, 3), c.scam_type, excerpt)
        return list(best.values())[:k]


class TtlCache:
    """검사 결과 캐시. 서버 한 대(uvicorn 프로세스 하나) 기준 메모리 구현임
    서버를 여러 대로 늘리면 check_cache 테이블(db/schema.sql)로 옮김"""

    def __init__(self, ttl_seconds: int = 86_400, max_items: int = 5_000) -> None:
        self.ttl = ttl_seconds
        self.max_items = max_items
        self._store: dict[str, tuple[float, Any]] = {}

    @staticmethod
    def key(kind: str, value: str) -> str:
        return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()

    def get(self, key: str) -> Any | None:
        item = self._store.get(key)
        if item is None or item[0] < time.time():
            self._store.pop(key, None)
            return None
        return item[1]

    def set(self, key: str, value: Any, ttl_seconds: float | None = None) -> None:
        # 가득 찼을 때 새 키만 가장 오래 넣은 것을 밀어냄 (있는 키를 덮어쓸 때는 지울 필요가 없음)
        if key not in self._store and len(self._store) >= self.max_items:
            self._store.pop(next(iter(self._store)))
        self._store[key] = (time.time() + (self.ttl if ttl_seconds is None else ttl_seconds), value)

    def clear(self) -> None:
        self._store.clear()


blocklist: BlocklistStore = MemoryBlocklistStore()
safe_browsing: SafeBrowsingClient | None = None
domain_age: RdapDomainAge | None = None
cert_age: CertAge | None = None
case_search = CaseSearch()
reports: ReportStore = MemoryReportStore()
sightings: SightingStore = MemorySightingStore()
malware_bazaar: MalwareBazaar | None = None
llm_judge: Judge = NoJudge()
# 자체 분류 모델 (app.ai.classifier). 모델 파일이 없거나 설정에서 끄면 None
classifier = None
# 0점 메시지까지 분류 모델이 볼지 (settings.scam_classifier_wide)
classifier_wide = True
# URL 결과는 새 위협을 놓치지 않게 1시간, Safe Browsing 일치 결과는 cacheDuration까지만 둠
cache = TtlCache(ttl_seconds=3_600)
