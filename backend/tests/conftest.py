import pytest
from fastapi.testclient import TestClient

from app import services
from app.blocklist import MemoryBlocklistStore
from app.llm import NoJudge
from app.main import app
from app.rate_limit import limiter
from app.reports import MemoryReportStore


@pytest.fixture(autouse=True)
def _reset_state():
    limiter.reset()
    services.cache.clear()
    services.blocklist = MemoryBlocklistStore()
    services.safe_browsing = None
    services.domain_age = None
    services.case_search = services.CaseSearch()
    services.llm_judge = NoJudge()
    services.reports = MemoryReportStore()
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, headers={"X-Install-Id": "test-install-0001"})
