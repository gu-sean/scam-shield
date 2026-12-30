import pytest
from fastapi.testclient import TestClient

from app import services
from app.ai.llm import NoJudge
from app.main import app
from app.rate_limit import limiter
from app.stores.blocklist import MemoryBlocklistStore
from app.stores.reports import MemoryReportStore
from app.stores.sightings import MemorySightingStore


@pytest.fixture(autouse=True)
def _reset_state():
    limiter.reset()
    services.cache.clear()
    services.blocklist = MemoryBlocklistStore()
    services.safe_browsing = None
    services.domain_age = None
    services.cert_age = None
    services.case_search = services.CaseSearch()
    services.llm_judge = NoJudge()
    services.classifier_wide = False
    services.classifier = None  # 자체 분류 모델은 tests/test_classifier.py에서 따로 봄
    services.reports = MemoryReportStore()
    services.sightings = MemorySightingStore()
    services.malware_bazaar = None
    yield


@pytest.fixture
def client() -> TestClient:
    return TestClient(app, headers={"X-Install-Id": "test-install-0001"})
