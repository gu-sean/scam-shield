"""보도자료 본문을 검색 단위(청크)로 나누고, 청크마다 사기 유형을 붙인다.

정부 보도자료는 "□ (피해 유형) ..." 같은 네모 머리표로 문단이 나뉘므로 그 경계에서 자른다.
사기 수법 설명이 없는 문단(담당자 연락처, 행사 안내 등)은 버린다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.schemas import ScamType

MIN_CHARS = 120
MAX_CHARS = 700

# 절 제목: "Ⅱ. 주요 내용", "2 가족을 사칭한 ..." (이 경계를 넘어 합치지 않는다)
_SECTION_START = re.compile(r"\n(?=\s*(?:[Ⅰ-Ⅹ]\.|\d{1,2}\s{1,3}[^\d\s.]))")
# 절 안의 문단 머리표: □ ■ ① ❶
_BLOCK_START = re.compile(r"\n(?=\s*(?:[□■▣◼]|[①-⑳❶-❿]))")
_HEADER_LINE = re.compile(
    r"(?m)^.*(?:보도\s*시점|배포\s*시점|배포\s*\d{4}|엠바고|담당\s*부서|책임자|담당자|<\s*\d+\.\s*\d+\.\s*\(.\)).*$"
    r"|^\s*(?:보\s*도\s*자\s*료|보도참고자료|경\s*찰\s*청|금\s*융\s*위\s*원\s*회)\s*$"
)
_SENTENCE_END = re.compile(r"(?<=[.다요!?])\s+")
_BOILERPLATE = re.compile(
    r"담당 부서|담당자|책임자|문의\s*:|☎\s*\d|공공누리|저작권|무단 전재|배포 \d{4}|보도시점|붙임\s*\d|\.go\.kr\b"
)

# 유형별 수법 단서. 개수가 많은 쪽으로 분류한다.
TYPE_KEYWORDS: dict[ScamType, tuple[str, ...]] = {
    "secondhand": (
        "중고거래",
        "중고 거래",
        "중고나라",
        "번개장터",
        "당근",
        "안전결제",
        "안전거래",
        "직거래",
        "택배거래",
        "판매자",
        "구매자",
        "물품대금",
        "거래대금",
        "외화 거래",
    ),
    "impersonation": (
        "메신저피싱",
        "메신저 피싱",
        "지인 사칭",
        "지인을 사칭",
        "가족을 사칭",
        "가족·지인",
        "자녀",
        "엄마",
        "아빠",
        "휴대폰 고장",
        "액정",
        "수사기관",
        "검찰",
        "금융감독원 직원",
        "기관 사칭",
        "기관을 사칭",
        "대출 빙자",
        "저금리",
        "대환대출",
        "명의도용",
    ),
    "phishing": (
        "스미싱",
        "인터넷주소",
        "URL",
        "링크",
        "악성앱",
        "악성 앱",
        "피싱사이트",
        "가짜 사이트",
        "허위 사이트",
        "택배",
        "과태료",
        "범칙금",
        "QR",
        "큐싱",
        "부고",
        "청첩장",
        "원격조종",
    ),
}
_PRIORITY: tuple[ScamType, ...] = ("secondhand", "impersonation", "phishing")
MIN_KEYWORD_HITS = 2
FRAUD_CUE = re.compile(r"사기|피싱|스미싱|사칭|편취|가로채|속여|속이|피해|범죄|가짜|허위|악성|주의하|의심")


@dataclass(frozen=True)
class Chunk:
    content: str
    scam_type: ScamType


def clean_text(text: str) -> str:
    text = text.replace("\r", "\n").replace("\xa0", " ").replace("​", "")
    text = re.sub(r"(?m)^\s*-\s*\d+\s*-\s*$", "", text)  # 쪽 번호 "- 3 -"
    text = _HEADER_LINE.sub("", text)  # 보도시점·배포·담당 부서 같은 머리글 줄
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def classify(text: str) -> ScamType | None:
    """사기 단서가 없는 문단(플랫폼 정책, 직거래 장터 등)은 유형 단어가 있어도 사례로 보지 않는다."""
    if not FRAUD_CUE.search(text):
        return None
    counts = {t: sum(text.count(k) for k in kws) for t, kws in TYPE_KEYWORDS.items()}
    if sum(counts.values()) < MIN_KEYWORD_HITS:
        return None
    best = max(counts.values())
    return next(t for t in _PRIORITY if counts[t] == best)


def _split_long(block: str) -> list[str]:
    if len(block) <= MAX_CHARS:
        return [block]
    parts: list[str] = []
    current = ""
    for sentence in _SENTENCE_END.split(block):
        if current and len(current) + len(sentence) + 1 > MAX_CHARS:
            parts.append(current)
            current = sentence
        else:
            current = f"{current} {sentence}".strip()
    if current:
        parts.append(current)
    return parts


def _merge_short(blocks: list[str]) -> list[str]:
    """짧은 문단은 다음 문단과 합친다 (절 제목 + 첫 문단, 한 줄짜리 문단)."""
    merged: list[str] = []
    buf = ""
    for block in blocks:
        buf = f"{buf}\n{block}" if buf else block
        if len(buf) >= MIN_CHARS:
            merged.append(buf)
            buf = ""
    if buf:
        if merged and len(merged[-1]) + len(buf) <= MAX_CHARS:
            merged[-1] = f"{merged[-1]}\n{buf}"
        else:
            merged.append(buf)
    return merged


def split_chunks(text: str) -> list[Chunk]:
    """절(번호 제목) 단위로 먼저 나누고, 절 안에서 □ 문단을 묶는다. 절 경계를 넘어 합치지 않는다."""
    chunks: list[Chunk] = []
    for section in _SECTION_START.split("\n" + clean_text(text)):
        blocks = [b.strip() for b in _BLOCK_START.split("\n" + section) if b.strip()]
        for block in _merge_short(blocks):
            for part in _split_long(block):
                if len(part) < MIN_CHARS // 2 or len(_BOILERPLATE.findall(part)) >= 2:
                    continue
                if scam_type := classify(part):
                    chunks.append(Chunk(content=part, scam_type=scam_type))
    return chunks
