"""배포 전 관문: 새 모델이 지금 모델보다 나빠지지 않았는지 고정 평가 묶음으로 잼

    uv run python ml/gate.py --candidate ml/data/cand_xxx [--quick]

- 묶음: 새 문장 1·2·3·4·5 (ml/fresh_test*.tsv), 우회 문장 (새 문장 1을 기호·띄어쓰기로 비튼 것),
  변형 다섯 가지 (새 문장 1~5를 전각·띄어쓰기·점으로 바꾼 것, ml/variants.py),
  합성 대화 (ml/eval_conversation.py),
  신고 평가분 (eval/reported.tsv의 학습 안 한 반쪽, 있으면), 공개 데이터 test 사기·스팸 (ml/data/korean_message,
  --quick이면 건너뜀. 모델 하나에 약 15분)
- 판정은 서버 설정 그대로(규칙 + 모델, 0점 메시지까지). LLM은 끈 채로
- 잡음: '주의' 이상. 스팸 묶음은 '광고·스팸 같음' 안내도 잡은 것으로 셈 (스팸은 위험도를 올리지 않으므로)
- 오탐: 정상 문장이 '주의' 이상. 정상에 붙은 스팸 안내는 따로 세어 보여 줌
- 묶음마다 재현율이 2%p 넘게 줄거나 오탐이 0.5%p 넘게 늘면 실패 (종료 코드 1)
- 결과는 모델 파일 해시별로 ml/data/gate_cache.json에 남겨 같은 모델을 다시 재지 않음
- 통과해도 VM 컨테이너 안에서 확률이 같은지는 deploy/check_model.ps1로 따로 봄 (upload.ps1이 자동으로 부름)
"""

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml"))

from eval_conversation import conversations  # noqa: E402
from eval_fresh import load_fresh  # noqa: E402
from variants import VARIANTS  # noqa: E402

from app import services  # noqa: E402
from app.ai.classifier import CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD, MODEL_DIR, ScamClassifier  # noqa: E402
from app.ai.llm import NoJudge  # noqa: E402
from app.checks import advice as advice_check  # noqa: E402
from app.checks import text as text_check  # noqa: E402
from app.schemas import CheckTextRequest  # noqa: E402
from app.stores.blocklist import MemoryBlocklistStore  # noqa: E402
from app.stores.reports import MemoryReportStore  # noqa: E402

MAX_RECALL_DROP = 0.02
MAX_FPR_RISE = 0.005
CACHE = ROOT / "ml" / "data" / "gate_cache.json"
REPORTED = ROOT / "eval" / "reported.tsv"
VERSION = "v11"  # 재는 방식이 바뀌면 올림 (캐시를 새로 채움)

Row = tuple[int, str]


def perturb(text: str, rnd: random.Random) -> str:
    """사기꾼이 필터를 피하려고 쓰는 꼴: 낱말 사이 기호, 한 글자씩 띄어 쓰기, 이모지"""
    words = text.split(" ")
    for i, w in enumerate(words):
        if len(w) >= 2 and rnd.random() < 0.35:
            sep = rnd.choice([".", "*", " ", "_", "/"])
            words[i] = sep.join(w)
    out = " ".join(words)
    return out + rnd.choice(["", " 🙏", " ㅎㅎ", " ^^"])


def suites(quick: bool) -> dict[str, tuple[list[Row], bool]]:
    """이름 → (문장, 스팸 안내도 잡은 것으로 셀지)"""
    fresh1 = [(y, t) for y, _, t in load_fresh()]
    rnd = random.Random(0)
    out: dict[str, tuple[list[Row], bool]] = {
        "새 문장 1": (fresh1, False),
        "새 문장 2": ([(y, t) for y, _, t in load_fresh(ROOT / "ml" / "fresh_test2.tsv")], False),
        "새 문장 3": ([(y, t) for y, _, t in load_fresh(ROOT / "ml" / "fresh_test3.tsv")], False),
        "새 문장 4": ([(y, t) for y, _, t in load_fresh(ROOT / "ml" / "fresh_test4.tsv")], False),
        "새 문장 5": ([(y, t) for y, _, t in load_fresh(ROOT / "ml" / "fresh_test5.tsv")], False),
        "우회 문장": ([(y, perturb(t, rnd)) for y, t in fresh1], False),
        "합성 대화": ([(y, t) for y, _, t in conversations()], False),
    }
    fresh = [row for n in range(1, 6) for row in out[f"새 문장 {n}"][0]]
    for name, change in VARIANTS.items():
        out[f"변형: {name}"] = ([(y, change(t)) for y, t in fresh], False)
    if REPORTED.exists():
        from external import split_of

        # 학습에 넣지 않은 반쪽만 (train_classifier.load가 test 쪽을 뺌)
        rows = [(y, t) for y, _, t in load_fresh(REPORTED) if split_of(t) == "test"]
        if rows and 0 < sum(y for y, _ in rows) < len(rows):  # 사기·정상이 둘 다 있어야 측정함
            out["신고 평가분"] = (rows, False)
    if not quick:
        from external import KOREAN_MESSAGE, fraud_like, korean_message

        if KOREAN_MESSAGE.exists():
            rows = korean_message("test")
            normals = [(0, t) for y, _, t in rows if y == 0]
            out["공개 사기"] = ([(1, t) for y, _, t in rows if y == 1 and fraud_like(t)] + normals, False)
            out["공개 스팸"] = ([(1, t) for y, _, t in rows if y == 1 and not fraud_like(t)] + normals, True)
    return out


def model_hash(model_dir: Path) -> str:
    h = hashlib.sha256(VERSION.encode())
    for name in ("model.onnx", "tokenizer.json", "config.json"):
        if (model_dir / name).exists():
            h.update((model_dir / name).read_bytes())
    return h.hexdigest()[:16]


def judge(rows: list[Row], clf: ScamClassifier, count_spam: bool) -> list[float]:
    """[재현율, 오탐, 정상에 붙은 스팸 안내 비율]"""
    services.cache.clear()
    services.blocklist = MemoryBlocklistStore()
    services.reports = MemoryReportStore()
    services.safe_browsing = None
    services.domain_age = None
    services.llm_judge = NoJudge()
    services.classifier = clf
    services.classifier_wide = True
    text_check.CLASSIFIER_THRESHOLD = CLASSIFIER_THRESHOLD
    text_check.CLASSIFIER_WIDE_THRESHOLD = CLASSIFIER_WIDE_THRESHOLD
    hit = {0: 0, 1: 0}
    total = {0: 0, 1: 0}
    spam_on_normal = 0
    for y, text in rows:
        res = text_check.check_text(CheckTextRequest(text=text[:2000]))
        spam = advice_check.SPAM_SIGNAL in res.signals
        total[y] += 1
        hit[y] += res.risk != "low" or (y == 1 and count_spam and spam)
        spam_on_normal += y == 0 and spam
    return [hit[1] / max(total[1], 1), hit[0] / max(total[0], 1), spam_on_normal / max(total[0], 1)]


def measure(model_dir: Path, sets: dict[str, tuple[list[Row], bool]], cache: dict) -> dict[str, list[float]]:
    done = cache.setdefault(model_hash(model_dir), {})
    clf = None
    for name, (rows, count_spam) in sets.items():
        sig = f"{name}:{len(rows)}"
        if sig in done:
            continue
        clf = clf or ScamClassifier(model_dir)
        print(f"  {model_dir.name}: {name} {len(rows)}개 재는 중", flush=True)
        done[sig] = judge(rows, clf, count_spam)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
    return {name: done[f"{name}:{len(rows)}"] for name, (rows, _) in sets.items()}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True, help="새 모델 폴더 (model.onnx, tokenizer.json, config.json)")
    ap.add_argument("--baseline", default=str(MODEL_DIR), help="비교할 지금 모델 (기본: 서버 모델)")
    ap.add_argument("--quick", action="store_true", help="공개 데이터 test 건너뛰기")
    a = ap.parse_args()

    sets = suites(a.quick)
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    base = measure(Path(a.baseline), sets, cache)
    cand = measure(Path(a.candidate), sets, cache)

    ok = True
    print(f"{'묶음':10s} {'지금: 잡음·오탐·스팸표시':>24s} {'새 모델':>22s}")
    for name in sets:
        (br, bf, bs), (cr, cf, cs) = base[name], cand[name]
        bad = cr < br - MAX_RECALL_DROP or cf > bf + MAX_FPR_RISE or cs > bs + MAX_FPR_RISE
        ok &= not bad
        verdict = "실패" if bad else "통과"
        print(f"{name:10s} {br:7.1%} · {bf:5.1%} · {bs:5.1%}   {cr:7.1%} · {cf:5.1%} · {cs:5.1%}  {verdict}")
    if a.quick:
        print("(--quick: 공개 데이터 test는 재지 않음. 배포 전에는 빼지 말고 돌릴 것)")
    print("관문 통과" if ok else "관문 실패: 배포하지 말 것")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
