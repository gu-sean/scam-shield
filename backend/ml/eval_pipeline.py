"""규칙만 vs 규칙 + 자체 분류 모델: 최종 판정('주의' 이상)의 사기 재현율과 정상 오탐을 잼

모델 확률은 교차 검증에서 그 문장을 처음 본 모델이 낸 값(ml/cv_oof.json)을 씀. 학습에 쓴 문장으로
재면 점수가 부풀려지기 때문. LLM은 끈 상태(사용자 키 없음)로 잼

    python ml/train_classifier.py --cv     # cv_oof.json 만들기
    uv run python ml/eval_pipeline.py [--oof ml/cv_oof_seed7.json]   # 다른 seed로 나눈 교차 검증 결과로 재기
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import services  # noqa: E402
from app.ai.llm import NoJudge  # noqa: E402
from app.checks import text as text_check  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402
from app.schemas import CheckTextRequest  # noqa: E402
from app.stores.blocklist import MemoryBlocklistStore  # noqa: E402
from app.stores.reports import MemoryReportStore  # noqa: E402


class OofClassifier:
    def __init__(self, probs: dict[str, float]) -> None:
        self.probs = probs
        self.calls = 0

    def scam_probability(self, masked_text: str) -> float:
        self.calls += 1
        return self.probs.get(masked_text, 0.0)


def load_rows() -> list[tuple[int, str]]:
    seen: set[str] = set()
    rows = []
    for f in sorted((ROOT / "eval").rglob("*.tsv")):
        if "urls" in f.parts:
            continue
        for line in f.read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2 or parts[-1] in seen:
                continue
            seen.add(parts[-1])
            rows.append((0 if parts[0] == "normal" else 1, parts[-1]))
    return rows


def run(rows, classifier, threshold: float, wide: float = 1.01) -> tuple[float, float]:
    """wide: 규칙이 못 본(0점) 메시지까지 모델이 볼 때의 문턱. 1을 넘으면 그 길을 끔"""
    services.cache.clear()
    services.blocklist = MemoryBlocklistStore()
    services.reports = MemoryReportStore()
    services.safe_browsing = None
    services.domain_age = None
    services.llm_judge = NoJudge()
    services.classifier = classifier
    text_check.CLASSIFIER_THRESHOLD = threshold
    text_check.CLASSIFIER_WIDE_THRESHOLD = wide
    services.classifier_wide = wide <= 1
    hit = {0: 0, 1: 0}
    total = {0: 0, 1: 0}
    for y, text in rows:
        risk = text_check.check_text(CheckTextRequest(text=text[:2000])).risk
        total[y] += 1
        hit[y] += risk != "low"
    return hit[1] / total[1], hit[0] / total[0]


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--oof", default=str(ROOT / "ml" / "cv_oof.json"))
    probs = json.loads(Path(ap.parse_args().oof).read_text(encoding="utf-8"))
    rows = load_rows()
    missing = sum(mask_text(t) not in probs for _, t in rows)
    print(f"문장 {len(rows)} (교차 검증 확률 없는 문장 {missing})")
    recall, fpr = run(rows, None, 1.0)
    print(f"규칙만:            사기 재현율 {recall:.1%}, 정상 오탐 {fpr:.1%}")
    for t in (0.8, 0.85):
        clf = OofClassifier(probs)
        recall, fpr = run(rows, clf, t)
        print(f"규칙 + 모델 {t:.2f}: 사기 재현율 {recall:.1%}, 정상 오탐 {fpr:.1%} (모델 호출 {clf.calls})")
    # 0점 메시지까지 모델이 볼 때
    for w in (0.85, 0.9, 0.93, 0.95):
        clf = OofClassifier(probs)
        recall, fpr = run(rows, clf, 0.85, w)
        print(f"규칙 + 모델 0.85, 0점 메시지 {w:.2f}: 사기 재현율 {recall:.1%}, 정상 오탐 {fpr:.1%}")


if __name__ == "__main__":
    main()
