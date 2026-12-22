from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """환경 변수(.env)에서 읽는 설정. 키가 비어 있으면 해당 외부 연동은 건너뛴다."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: str = "local"
    database_url: str = "postgresql://scam:scam@localhost:5432/scam_shield"

    # 검사 결과 집계에서 번호를 되짚지 못하게 섞는 비밀값. 비우면 DATABASE_URL(비밀번호 포함)을 쓴다.
    # 바뀌면 쌓인 7일치 집계만 새로 시작한다
    hash_secret: str = ""

    # 외부 API 키 (비어 있으면 비활성)
    safe_browsing_api_key: str = ""
    urlhaus_auth_key: str = ""  # abuse.ch 키: URLhaus와 MalwareBazaar(파일 해시)가 함께 쓴다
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

    # 자체 사기 문장 분류 모델 (KoELECTRA-small int8, 메모리 약 60MB). LLM 판정이 없을 때만 쓴다
    scam_classifier: bool = True
    # 규칙이 하나도 못 본(0점) 메시지까지 분류 모델이 '주의'로 올릴지. KcELECTRA-base 모델로 공개 평가 데이터에서
    # 돈·정보·사칭 사기 35%→48%, 정상 오탐 0%→0.7% (docs/development.md '자체 분류 모델'). 오탐이 문제면 false
    scam_classifier_wide: bool = True

    # 도메인 생성일 조회 (RDAP, 키 필요 없음). 오프라인 개발 때는 false
    domain_age_lookup: bool = True
    # 등록일을 모르는 도메인(.io·.de 등)은 인증서 첫 발급일로 어림한다 (crt.sh, 키 필요 없음)
    cert_age_lookup: bool = True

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
