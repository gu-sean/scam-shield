import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from app import feedback as feedback_mod
from app import services
from app.ai.classifier import load_classifier
from app.ai.embedding import BgeM3Embedder, bge_m3_downloaded
from app.ai.llm import describe, judge_from_settings
from app.cases.store import PostgresCaseStore
from app.checks import files
from app.checks import text as text_check
from app.checks import url as url_check
from app.config import get_settings
from app.detection.brands import BRANDS
from app.lookups.cert_age import CertAge
from app.lookups.domain_age import RdapDomainAge
from app.lookups.malware_bazaar import MalwareBazaar
from app.lookups.safe_browsing import SafeBrowsingClient
from app.rate_limit import InstallId, SettingsDep
from app.schemas import (
    BlocklistPrefixes,
    BrandOut,
    CheckFileRequest,
    CheckFileResponse,
    CheckTextRequest,
    CheckTextResponse,
    CheckUrlRequest,
    CheckUrlResponse,
    FeedbackRequest,
    IdentifierReport,
    ReportReceived,
)
from app.stores.blocklist import PREFIX_HEX_LEN, PostgresBlocklistStore, now_iso
from app.stores.db import open_pool
from app.stores.reports import PostgresReportStore, network_hash, reporter_hash
from app.stores.sightings import Checker, PostgresSightingStore, SightingKeys

log = logging.getLogger("uvicorn.error")  # uvicorn이 이미 출력하도록 설정해 둔 로거


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """설정에 따라 실제 저장소·외부 API 클라이언트를 끼움. 없으면 메모리·비활성으로 동작함"""
    settings = get_settings()
    pool = open_pool(settings.database_url, "api")
    if pool:
        services.blocklist = PostgresBlocklistStore(pool)
        services.reports = PostgresReportStore(pool)
        services.sightings = PostgresSightingStore(pool, SightingKeys(settings.hash_secret or settings.database_url))
    if settings.domain_age_lookup:
        services.domain_age = RdapDomainAge()
        if settings.cert_age_lookup:
            services.cert_age = CertAge()
    if settings.safe_browsing_api_key:
        services.safe_browsing = SafeBrowsingClient(settings.safe_browsing_api_key)
    if settings.urlhaus_auth_key:
        services.malware_bazaar = MalwareBazaar(settings.urlhaus_auth_key)
    services.llm_judge = judge_from_settings(settings)
    if settings.scam_classifier:
        services.classifier = load_classifier()
        services.classifier_wide = settings.scam_classifier_wide
    case_note = "DB 없음"
    if not settings.case_search:
        case_note = "끔 (CASE_SEARCH=false)"
    elif pool:
        case_store = PostgresCaseStore(pool)
        chunks = case_store.count_chunks()
        if chunks == 0:
            case_note = "사례 없음 (app.jobs.collect_cases 실행 필요)"
        elif not bge_m3_downloaded():
            case_note = "bge-m3 모델 없음 (collect_cases를 한 번 돌리면 내려받음)"
        else:
            services.case_search = services.CaseSearch(case_store, BgeM3Embedder())
            case_note = f"사용 (청크 {chunks}개)"
    log.info(
        "블랙리스트: %s, Safe Browsing: %s, 유사 사례: %s, LLM: %s, 분류 모델: %s",
        "Postgres" if pool else "메모리",
        "사용" if services.safe_browsing else "키 없음",
        case_note,
        describe(services.llm_judge),
        "사용" if services.classifier else "끔",
    )
    yield
    if pool:
        pool.close()


# 운영(ENV=production)에서는 API 문서 화면(/docs, /redoc, /openapi.json)을 열지 않음
_public_docs = get_settings().env != "production"
app = FastAPI(
    title="Scam Shield API",
    version="0.1.0",
    lifespan=lifespan,
    # Caddy도 64KB로 막지만, 프록시 없이 띄웠을 때도 큰 본문을 끝까지 읽지 않게 서버에서 한 번 더 막음 (413)
    max_body_size=64 * 1024,
    docs_url="/docs" if _public_docs else None,
    redoc_url="/redoc" if _public_docs else None,
    openapi_url="/openapi.json" if _public_docs else None,
)

# 확장의 백그라운드 서비스 워커는 host_permissions로 CORS 없이 호출하지만,
# 팝업 등에서 직접 부를 때를 대비해 확장 출처만 허용함
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^chrome-extension://[a-p]{32}$",
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "X-Install-Id"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


# 웹스토어에 넣는 공개 주소. docs/privacy.md를 고치면 app.jobs.export_privacy로 다시 만듦
_PRIVACY = (Path(__file__).parent / "privacy.html").read_text(encoding="utf-8")


@app.api_route("/privacy", methods=["GET", "HEAD"], include_in_schema=False)
def privacy() -> HTMLResponse:
    return HTMLResponse(_PRIVACY, headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'"})


@app.get("/v1/brands", response_model=list[BrandOut])
def brands() -> list[BrandOut]:
    return [
        BrandOut(name=b.name, keywords=list(b.keywords), official_domains=list(b.official_domains), fuzzy=b.fuzzy)
        for b in BRANDS
    ]


# 목록은 하루 한 번(sync_feeds) 바뀌는데 설치마다 하루 한 번 받아 가므로, DB를 매번 훑지 않고 10분 동안 재사용함
PREFIXES_CACHE_SECONDS = 600


@app.get("/v1/blocklist/prefixes", response_model=BlocklistPrefixes)
def blocklist_prefixes(response: Response) -> BlocklistPrefixes:
    """확장이 하루 한 번 받아 감. 호스트 원문이 아니라 해시 앞부분만 줌"""
    response.headers["Cache-Control"] = "public, max-age=3600"
    key = services.TtlCache.key("blocklist", "prefixes")
    if (cached := services.cache.get(key)) is not None:
        return cached
    prefixes = services.blocklist.host_prefixes()
    body = BlocklistPrefixes(
        prefix_hex_len=PREFIX_HEX_LEN, count=len(prefixes), generated_at=now_iso(), prefixes=prefixes
    )
    services.cache.set(key, body, PREFIXES_CACHE_SECONDS)
    return body


@app.post("/v1/check/url", response_model=CheckUrlResponse)
def check_url(req: CheckUrlRequest, _: InstallId) -> CheckUrlResponse:
    return url_check.check_url(req)


@app.post("/v1/check/text", response_model=CheckTextResponse)
def check_text(
    req: CheckTextRequest, install_id: InstallId, settings: SettingsDep, request: Request
) -> CheckTextResponse:
    if len(req.text) > settings.max_text_length:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"텍스트는 {settings.max_text_length}자까지 검사할 수 있습니다.",
        )
    client_ip = request.client.host if request.client else None
    return text_check.check_text(req, Checker(reporter_hash(install_id), network_hash(client_ip)))


@app.post("/v1/check/file", response_model=CheckFileResponse)
def check_file(req: CheckFileRequest, _: InstallId) -> CheckFileResponse:
    """파일 본문은 받지 않음. 확장이 브라우저 안에서 본 특징과 SHA-256만 받음"""
    return files.check_file(req)


@app.post("/v1/report/identifier", response_model=ReportReceived, status_code=status.HTTP_202_ACCEPTED)
def report_identifier(req: IdentifierReport, install_id: InstallId, request: Request) -> ReportReceived:
    """신고 수는 돌려주지 않음 (어떤 번호가 몇 번 신고됐는지 떠보는 데 쓰이지 않게)
    클라이언트 IP는 Caddy가 넘긴 X-Forwarded-For를 uvicorn --proxy-headers가 풀어 준 값임"""
    client_ip = request.client.host if request.client else None
    services.reports.report_identifier(req.kind, req.value_hash, reporter_hash(install_id), network_hash(client_ip))
    return ReportReceived(received=True)


@app.post("/v1/feedback", response_model=ReportReceived, status_code=status.HTTP_202_ACCEPTED)
def feedback(req: FeedbackRequest, install_id: InstallId) -> ReportReceived:
    item = feedback_mod.build_item(req.kind, req.target, req.input, reporter_hash(install_id))
    return ReportReceived(received=services.reports.add_feedback(item))
