"""API 요청·응답 모델. 바꾸면 docs/openapi.json을 다시 내보낸다."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

Risk = Literal["low", "caution", "high"]
# 계좌·번호는 확장이 숫자만 남겨 만든 SHA-256 해시(소문자 16진수 64자)로만 받는다
IdentifierHash = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
LocalSignalCode = Annotated[str, Field(max_length=40)]
ScamType = Literal["phishing", "impersonation", "secondhand"]


class Reason(BaseModel):
    code: str
    message: str


class SimilarCase(BaseModel):
    title: str
    source: str
    url: str
    similarity: float
    scam_type: ScamType
    excerpt: str  # 사례 문서에서 가장 비슷한 문단 앞부분


class CheckUrlRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    local_signals: list[LocalSignalCode] = Field(default_factory=list, max_length=20)

    @field_validator("url")
    @classmethod
    def _drop_fragment(cls, v: str) -> str:
        """'#' 뒤는 판정에 쓰지 않고 토큰이 들어갈 수 있으므로 외부(Safe Browsing)로 넘기지 않는다."""
        return v.split("#", 1)[0] or v


class CheckUrlResponse(BaseModel):
    risk: Risk
    score: int
    reasons: list[Reason]
    official_url: str | None = None
    # Safe Browsing 결과를 쓸 때 경고에 반드시 표시할 출처와 링크 (이용 조건)
    attribution: list[str] = Field(default_factory=list)
    advisory_url: str | None = None
    learn_more_url: str | None = None
    cached: bool = False


class CheckTextRequest(BaseModel):
    # 실제 한도는 설정(max_text_length, 기본 2,000자)이 본다. 이 값은 설정을 늘려도 넘지 않는 바깥 울타리다
    text: str = Field(min_length=1, max_length=20_000)
    context: Literal["messenger", "secondhand", "email", "other"] = "other"
    identifier_hashes: list[IdentifierHash] = Field(default_factory=list, max_length=10)


class CheckTextResponse(BaseModel):
    risk: Risk
    score: int
    scam_type: ScamType | None
    summary: str
    signals: list[str]
    similar_cases: list[SimilarCase]
    actions: list[str]
    reported_identifier: bool = False
    llm_used: bool = False
    attribution: list[str] = Field(default_factory=list)
    advisory_url: str | None = None


class IdentifierReport(BaseModel):
    """사기 계좌·전화번호 신고. 원문 대신 숫자만 남긴 SHA-256 해시를 보낸다."""

    kind: Literal["account", "phone"]
    value_hash: IdentifierHash


class FeedbackRequest(BaseModel):
    """검사 결과가 틀렸다는 신고. 서버는 원문을 저장하지 않는다."""

    kind: Literal["false_positive", "false_negative"]
    target: Literal["url", "text"]
    input: str = Field(min_length=1, max_length=2048)


class ReportReceived(BaseModel):
    received: bool  # 같은 신고를 이미 받았으면 False


class BrandOut(BaseModel):
    name: str
    keywords: list[str]
    official_domains: list[str]
    fuzzy: bool = True


class BlocklistPrefixes(BaseModel):
    """확장이 내려받는 위험 호스트 해시 prefix 목록 (호스트 SHA-256 앞 8자리)."""

    prefix_hex_len: int
    count: int
    generated_at: str
    prefixes: list[str]
