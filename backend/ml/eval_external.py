"""공개 평가 데이터(meal-bbang/Korean_message, 학습에 쓰지 않음)로 분류 모델과 최종 판정을 잰다.

    uv run python ml/eval_external.py [--split dev|test] [--model 모델폴더] [--show]

dev는 모델·설정을 고를 때, test는 마지막 보고 때만 본다 (ml/external.py).
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml"))

import numpy as np  # noqa: E402
from eval_pipeline import run  # noqa: E402
from external import korean_message  # noqa: E402

from app.classifier import CLASSIFIER_THRESHOLD, MODEL_DIR, ScamClassifier  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402


def auc(y: np.ndarray, p: np.ndarray) -> float:
    order = np.argsort(p)
    ranks = np.empty(len(p))
    ranks[order] = np.arange(1, len(p) + 1)
    n1 = y.sum()
    n0 = len(y) - n1
    return float((ranks[y == 1].sum() - n1 * (n1 + 1) / 2) / (n1 * n0))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev", choices=["dev", "test"])
    ap.add_argument("--model", default=str(MODEL_DIR))
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--no-pipeline", action="store_true", help="모델만 재기 (빠름)")
    a = ap.parse_args()

    rows = korean_message(a.split)
    y = np.array([r[0] for r in rows])
    print(f"Korean_message {a.split}: {len(rows)}개 (사기·스팸 {int(y.sum())}, 정상 {int((y == 0).sum())})")
    clf = ScamClassifier(Path(a.model))
    p = np.array([clf.scam_probability(mask_text(t)) for _, _, t in rows])
    print(f"모델만: AUC {auc(y, p):.3f}")
    for th in (0.5, 0.8, 0.85, 0.9):
        print(f"  기준 {th:.2f}: 사기 재현율 {(p[y == 1] >= th).mean():.1%}, 정상 오탐 {(p[y == 0] >= th).mean():.1%}")
    kinds = sorted({k for _, k, _ in rows})
    for k in kinds:
        m = np.array([r[1] == k for r in rows])
        print(f"  {k}: {m.sum()}개, 기준 {CLASSIFIER_THRESHOLD} 이상 {(p[m] >= CLASSIFIER_THRESHOLD).mean():.1%}")
    if a.show:
        prob = dict(zip([t for _, _, t in rows], p, strict=True))
        print("높게 본 정상 문장:")
        for t in sorted((t for yy, _, t in rows if not yy), key=lambda t: -prob[t])[:15]:
            print(f"  {prob[t]:.2f} {t[:90]}")
        print("낮게 본 사기 문장:")
        for t in sorted((t for yy, _, t in rows if yy), key=lambda t: prob[t])[:15]:
            print(f"  {prob[t]:.2f} {t[:90]}")
    if a.no_pipeline:
        return
    pairs = [(yy, t) for yy, _, t in rows]
    rec, fpr = run(pairs, None, 1.0)
    print(f"규칙만:              사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    rec, fpr = run(pairs, clf, CLASSIFIER_THRESHOLD)
    print(f"규칙 + 모델 (기본):  사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    rec, fpr = run(pairs, clf, CLASSIFIER_THRESHOLD, 0.9)
    print(f"0점 메시지까지 0.90: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")


if __name__ == "__main__":
    main()
