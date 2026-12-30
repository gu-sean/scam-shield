"""평가셋(eval/messages.tsv)으로 텍스트 판정의 미탐·오탐을 잼

- "주의" 이상이면 사기로 판정한 것으로 봄
- 줄 내용 해시로 dev(80%)/test(20%)를 나눔. 규칙은 dev의 틀린 예만 보고 고치고, test는 마지막에 확인용으로 봄
- 외부 API(Safe Browsing)는 부르지 않음. --cases 를 주면 로컬 DB와 bge-m3로 유사 사례 검색까지 켬
- --llm 을 주면 .env의 LLM 키로 LLM 판정까지 켬 (무료 한도를 고려해 요청 사이에 간격을 둠)

    uv run python -m app.jobs.evaluate            # 규칙만
    uv run python -m app.jobs.evaluate --cases    # 규칙 + 유사 사례
    uv run python -m app.jobs.evaluate --cases --llm   # 규칙 + 유사 사례 + LLM
    uv run python -m app.jobs.evaluate --show test
    uv run python -m app.jobs.evaluate --file eval/holdout/holdout.tsv --show all   # 조정에 쓰지 않은 최종 확인용
    uv run python -m app.jobs.evaluate --file eval/holdout/*.tsv --llm      # 여러 파일을 한 표로 (규칙만과 비교)
"""

from __future__ import annotations

import argparse
import hashlib
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from app import services
from app.checks import text as text_check
from app.jobs import utf8_console
from app.schemas import CheckTextRequest

EVAL_FILE = Path(__file__).resolve().parents[2] / "eval" / "messages.tsv"
LABELS = {"phishing", "impersonation", "secondhand", "normal"}
TEST_BUCKETS = 5  # 해시 % 5 == 0 → test


@dataclass(frozen=True)
class Example:
    label: str
    text: str

    @property
    def is_scam(self) -> bool:
        return self.label != "normal"

    @property
    def split(self) -> str:
        bucket = int(hashlib.sha256(self.text.encode()).hexdigest(), 16) % TEST_BUCKETS
        return "test" if bucket == 0 else "dev"


@dataclass(frozen=True)
class Outcome:
    example: Example
    risk: str
    score: int
    signals: tuple[str, ...]
    cases: int
    llm_used: bool = False
    asked_llm: bool = False  # LLM 키가 없어도, 서버라면 LLM에 물었을 메시지인지 (호출 비용 추정용)

    @property
    def flagged(self) -> bool:
        return self.risk != "low"

    @property
    def correct(self) -> bool:
        return self.flagged == self.example.is_scam


def load(path: Path = EVAL_FILE) -> list[Example]:
    examples: list[Example] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        label, sep, text = line.partition("\t")
        if not sep or label not in LABELS or not text.strip():
            raise ValueError(f"{path.name}:{n}: '라벨<TAB>본문' 형식이 아닙니다")
        # 붙여 넣은 대화(여러 줄)는 한 줄에 '\n' 두 글자로 적음
        examples.append(Example(label, text.strip().replace("\\n", "\n")))
    texts = [e.text for e in examples]
    if dupes := [t for t, c in Counter(texts).items() if c > 1]:
        raise ValueError(f"중복 문장: {dupes[:3]}")
    return examples


class _CountingJudge:
    """실제 판정기를 감싸 호출 여부만 셈. 키가 없으면 감싼 NoJudge가 None을 돌려줌"""

    def __init__(self, inner) -> None:
        self.inner = inner
        self.calls = 0

    def judge(self, masked_text: str, signals: list[str], cases: list[str] | None = None):
        self.calls += 1
        return self.inner.judge(masked_text, signals, cases)


def run(examples: list[Example], gap_seconds: float = 0.0) -> list[Outcome]:
    outcomes = []
    inner = services.llm_judge
    counter = _CountingJudge(inner)
    services.llm_judge = counter
    try:
        for ex in examples:
            services.cache.clear()
            before = counter.calls
            r = text_check.check_text(CheckTextRequest(text=ex.text))
            asked = counter.calls > before
            outcomes.append(Outcome(ex, r.risk, r.score, tuple(r.signals), len(r.similar_cases), r.llm_used, asked))
            if asked and gap_seconds:
                time.sleep(gap_seconds)
    finally:
        services.llm_judge = inner
    return outcomes


@dataclass(frozen=True)
class Metrics:
    n: int
    tp: int
    fp: int
    fn: int
    tn: int

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def fp_rate(self) -> float:
        return self.fp / (self.fp + self.tn) if self.fp + self.tn else 0.0


def metrics(outcomes: list[Outcome]) -> Metrics:
    c = Counter((o.example.is_scam, o.flagged) for o in outcomes)
    return Metrics(len(outcomes), c[True, True], c[False, True], c[True, False], c[False, False])


def report(outcomes: list[Outcome], show: str | None) -> str:
    lines = []
    for split in ("dev", "test", "all"):
        part = [o for o in outcomes if split == "all" or o.example.split == split]
        m = metrics(part)
        lines.append(
            f"[{split:4}] {m.n:3}건  재현율(사기 잡음) {m.recall:6.1%}  정밀도 {m.precision:6.1%}  "
            f"오탐률(정상→주의) {m.fp_rate:6.1%}  (TP {m.tp} FP {m.fp} FN {m.fn} TN {m.tn})"
        )
    lines.append("")
    for label in ("phishing", "impersonation", "secondhand"):
        part = [o for o in outcomes if o.example.label == label]
        hit = sum(o.flagged for o in part)
        lines.append(f"  {label:13} {hit:3}/{len(part):3} 잡음")
    asked = [o for o in outcomes if o.asked_llm]
    if outcomes:
        normal_asked = sum(1 for o in asked if not o.example.is_scam)
        lines.append(
            f"  LLM에 묻는 메시지: {len(asked)}건 ({len(asked) / len(outcomes):.0%}, 정상 {normal_asked}건)"
            " - 목표는 전체 검사의 20% 이하"
        )
        missed = [o for o in outcomes if o.example.is_scam and not o.flagged]
        if missed:
            lines.append(
                f"  놓친 사기 중 LLM에 묻는 것: {sum(o.asked_llm for o in missed)}/{len(missed)}건"
                " (LLM이 더 잡을 수 있는 몫)"
            )
    if any(o.llm_used for o in outcomes):
        lines.append(f"  LLM 판정을 거친 메시지: {sum(o.llm_used for o in outcomes)}건")
    lines.append(f"  사례가 붙은 정상 메시지: {sum(1 for o in outcomes if not o.example.is_scam and o.cases)}건")
    if show:
        wrong = [o for o in outcomes if not o.correct and (show == "all" or o.example.split == show)]
        lines.append(f"\n틀린 예 ({show}, {len(wrong)}건)")
        for o in sorted(wrong, key=lambda o: (o.example.label, -o.score)):
            kind = "놓침" if o.example.is_scam else "오탐"
            llm = " [LLM]" if o.llm_used else ""
            lines.append(f"  {kind} {o.example.label:13} {o.score:3}{llm} {list(o.signals)} | {o.example.text}")
    return "\n".join(lines)


def summary_row(path: Path, outcomes: list[Outcome]) -> str:
    """여러 파일을 잴 때의 한 줄 요약. LLM을 켜고 끈 두 번의 표를 나란히 보면 LLM이 더한 몫이 보임"""
    m = metrics(outcomes)
    asked = sum(o.asked_llm for o in outcomes)
    used = sum(o.llm_used for o in outcomes)
    return (
        f"{path.name:18} {m.n:4}건  재현율 {m.recall:6.1%}  오탐률 {m.fp_rate:5.1%}  "
        f"(FN {m.fn} FP {m.fp})  LLM 물음 {asked}  LLM 판정 {used}"
    )


def enable_case_search():  # -> ConnectionPool
    from app.ai.embedding import BgeM3Embedder, bge_m3_downloaded
    from app.cases.store import PostgresCaseStore
    from app.config import get_settings
    from app.stores.db import open_pool

    pool = open_pool(get_settings().database_url, "eval")
    if pool is None or not bge_m3_downloaded():
        if pool:
            pool.close()
        sys.exit("DB 또는 bge-m3 모델이 없어 유사 사례 검색을 켤 수 없습니다")
    services.case_search = services.CaseSearch(PostgresCaseStore(pool), BgeM3Embedder())
    return pool


def main(argv: list[str] | None = None) -> None:
    utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", action="store_true", help="로컬 DB의 유사 사례 검색도 켠다")
    parser.add_argument("--show", choices=["dev", "test", "all"], default="dev", help="틀린 예를 보여줄 범위")
    parser.add_argument("--llm", action="store_true", help=".env의 LLM 키로 LLM 판정도 켠다")
    parser.add_argument("--llm-gap", type=float, default=4.5, help="LLM 요청 간격(초), Gemini 무료 분당 15회")
    parser.add_argument(
        "--file",
        type=Path,
        nargs="+",
        default=[EVAL_FILE],
        help="평가 파일 (기본: eval/messages.tsv). 여러 개면 파일마다 한 줄 요약과 합계를 보여 준다",
    )
    args = parser.parse_args(argv)
    services.safe_browsing = None
    if args.llm:  # 키부터 봄: DB 연결을 연 뒤에 끝내면 연결 스레드가 남음
        from app.ai.llm import NoJudge, describe, judge_from_settings
        from app.config import get_settings

        services.llm_judge = judge_from_settings(get_settings())
        if isinstance(services.llm_judge, NoJudge):
            sys.exit(".env에 LLM 설정(LLM_BASE_URL·LLM_MODEL, GROQ_API_KEY, GEMINI_API_KEY 중 하나)이 없습니다")
        print(f"LLM: {describe(services.llm_judge)}", flush=True)
    pool = enable_case_search() if args.cases else None
    gap = args.llm_gap if args.llm else 0.0
    # PowerShell은 eval/holdout/*.tsv 같은 별표를 풀어 주지 않으므로 여기서 처리함
    files: list[Path] = []
    for path in args.file:
        files += sorted(path.parent.glob(path.name)) if any(c in path.name for c in "*?[") else [path]
    args.file = files
    try:
        if len(args.file) > 1:
            everything: list[Outcome] = []
            for path in args.file:
                part = run(load(path), gap)
                everything += part
                print(summary_row(path, part), flush=True)
            print(summary_row(Path("합계"), everything))
            return
        outcomes = run(load(args.file[0]), gap)
    finally:
        if pool:
            pool.close()
    print(report(outcomes, args.show))
    if args.cases:
        noisy = [o for o in outcomes if not o.example.is_scam and o.cases]
        print(f"\n사례가 붙은 정상 메시지 ({len(noisy)}건)")
        for o in noisy:
            print(f"  {o.risk} {o.score:3} 사례 {o.cases} {list(o.signals)} | {o.example.text}")


if __name__ == "__main__":
    main()
