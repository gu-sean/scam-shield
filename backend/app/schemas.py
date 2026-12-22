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


class ClientLlmVerdict(BaseModel):
    """사용자가 자기 LLM 키로 받은 판정. 서버가 돌려준 llm_request를 그대로 물어서 얻은 답이다.

    이 판정은 보낸 사람의 결과에만 쓰고 캐시에 남기지 않는다. 확실한 근거(위험 링크·신고 번호·고위험 문구)는
    '정상' 판정으로 깎지 않으므로, 꾸며 낸 판정으로 경고를 지울 수도 없다.
    """

    verdict: Literal["scam", "normal", "unsure"]
    reason: str = Field(default="", max_length=200)


class CheckTextRequest(BaseModel):
    # 실제 한도는 설정(max_text_length, 기본 2,000자)이 본다. 이 값은 설정을 늘려도 넘지 않는 바깥 울타리다
    text: str = Field(min_length=1, max_length=20_000)
    context: Literal["messenger", "secondhand", "email", "other"] = "other"
    identifier_hashes: list[IdentifierHash] = Field(default_factory=list, max_length=10)
    llm_verdict: ClientLlmVerdict | None = None


class LlmRequest(BaseModel):
    """규칙만으로 가르기 어려운 메시지. 확장이 사용자 키로 이 질문을 LLM에 묻고, 답을 llm_verdict로 다시 보낸다."""

    system: str
    prompt: str
    schema_: dict = Field(alias="schema", serialization_alias="schema")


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
    # 서버에 LLM 키가 없고 요청에 llm_verdict도 없을 때, LLM에 물어볼 만한 메시지면 채운다
    llm_request: LlmRequest | None = None


class CheckFileRequest(BaseModel):
    """파일 본문과 이름은 받지 않는다. 너무 큰 파일은 해시 없이 온다."""

    sha256: IdentifierHash | None = None
    kind: Literal["apk", "exe", "script", "archive", "office", "pdf", "image", "other"]
    signals: list[LocalSignalCode] = Field(default_factory=list, max_length=30)


class CheckFileResponse(BaseModel):
    risk: Risk
    score: int
    summary: str
    reasons: list[Reason]
    actions: list[str]
    hash_checked: bool = False  # 알려진 악성 파일 목록과 비교했는지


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
