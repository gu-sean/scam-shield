from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경 변수(.env)에서 읽는 설정. 키가 비어 있으면 해당 외부 연동은 건너뛴다."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "local"
    database_url: str = "postgresql://scam:scam@localhost:5432/scam_shield"

    # 외부 API 키 (비어 있으면 비활성)
    safe_browsing_api_key: str = ""
    urlhaus_auth_key: str = ""
    # LLM 판정: OpenAI 호환 API를 주는 곳이면 주소·키·모델로 고른다 (예: https://api.openai.com/v1).
    # 두 번째(LLM2_…)는 첫 번째가 실패할 때 쓴다. 그다음 Groq, Gemini 순서
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm2_base_url: str = ""
    llm2_api_key: str = ""
    llm2_model: str = ""
    groq_api_key: str = ""
    gemini_api_key: str = ""
    groq_model: str = "openai/gpt-oss-20b"
    gemini_model: str = "gemini-3.5-flash-lite"

    # 유사 사례 검색(bge-m3, 메모리 약 1.5GB). 메모리 1GB짜리 서버에서는 false로 끈다
    # (판정에는 영향 없음, "비슷한 실제 사례"와 LLM 참고 사례만 빠짐)
    case_search: bool = True

    # 도메인 생성일 조회 (RDAP, 키 필요 없음). 오프라인 개발 때는 false
    domain_age_lookup: bool = True

    # 요청량 제한 (설치 ID 기준)
    rate_limit_per_minute: int = 20
    rate_limit_per_day: int = 300
    # 접속 IP 기준 제한. 설치 ID는 지어낼 수 있어서 함께 건다. 통신사 NAT로 여러 사람이 한 IP를
    # 쓰는 경우가 있어 넉넉하게 둔다 (설치 한 곳 한도의 6~10배)
    rate_limit_ip_per_minute: int = 120
    rate_limit_ip_per_day: int = 3000

    # 입력 제한
    max_text_length: int = 2000


@lru_cache
def get_settings() -> Settings:
    return Settings()
