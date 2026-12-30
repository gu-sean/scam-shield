"""학습에 쓰지 않은 새 문장(ml/fresh_test.tsv)으로 배포한 모델을 잼

교차 검증 수치가 처음 보는 말투에서도 유지되는지 확인하는 용도.
서버가 쓰는 int8 ONNX 모델(app/models/scam_clf)을 그대로 읽음. LLM은 끈 상태로 잼

    uv run python ml/eval_fresh.py [--show] [--file ml/fresh_test2.tsv]
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml"))

from eval_pipeline import load_rows, run  # noqa: E402

from app.ai.classifier import CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD, ScamClassifier  # noqa: E402
from app.checks import text as text_check  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402
from app.schemas import CheckTextRequest  # noqa: E402


def load_fresh(path: Path = ROOT / "ml" / "fresh_test.tsv") -> list[tuple[int, str, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        label, text = line.split("\t", 1)
        # 여러 줄 문자는 \n으로 적어 둠
        rows.append((0 if label == "normal" else 1, label, text.replace("\\n", "\n")))
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="놓친 사기·오탐 문장 보이기")
    ap.add_argument("--file", default=str(ROOT / "ml" / "fresh_test.tsv"))
    ap.add_argument("--model", default=None, help="비교할 모델 폴더 (기본: 서버 모델)")
    a = ap.parse_args()

    fresh = load_fresh(Path(a.file))
    # 학습 문장 = eval/ 전체 + 학습 전용 보강 문장 (train_classifier.load와 같은 범위, torch 없이)
    extra = load_fresh(ROOT / "ml" / "train_extra.tsv")
    trained = {mask_text(t) for _, t in load_rows()} | {mask_text(t) for _, _, t in extra}
    overlap = sum(mask_text(t) in trained for _, _, t in fresh)
    n1 = sum(y for y, _, _ in fresh)
    print(f"새 문장 {len(fresh)} (사기 {n1}, 정상 {len(fresh) - n1}), 학습 문장과 겹침 {overlap}")

    clf = ScamClassifier(Path(a.model)) if a.model else ScamClassifier()
    prob = {t: clf.scam_probability(mask_text(t)) for _, _, t in fresh}
    print("모델만:")
    for th in (0.5, 0.8, 0.85, 0.9):
        rec = sum(prob[t] >= th for y, _, t in fresh if y) / n1
        fpr = sum(prob[t] >= th for y, _, t in fresh if not y) / (len(fresh) - n1)
        print(f"  기준 {th:.2f}: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")

    rows = [(y, t) for y, _, t in fresh]
    rec, fpr = run(rows, None, 1.0)
    print(f"규칙만:            사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    rec, fpr = run(rows, clf, 0.85)
    print(f"규칙 + 모델 0.85 (애매한 메시지만): 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    for w in (0.85, 0.9, 0.93, 0.95):
        rec, fpr = run(rows, clf, 0.85, w)
        print(f"규칙 + 모델 0.85, 0점 메시지 {w:.2f}: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")

    # 종류별 (서버 설정 그대로)
    run(rows, clf, CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD)  # 상태 맞추기
    by: dict[str, list[int]] = {}
    misses, falses = [], []
    for y, label, text in fresh:
        rule = _risk(text, None, 1.0, 1.01)
        both = _risk(text, clf, CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD)
        by.setdefault(label, [0, 0, 0])
        by[label][0] += 1
        by[label][1] += rule != "low"
        by[label][2] += both != "low"
        if y and both == "low":
            misses.append((prob[text], text))
        if not y and both != "low":
            falses.append((prob[text], both, rule, text))
    print(f"종류별 '주의' 이상 (규칙만 → 서버 설정 {CLASSIFIER_THRESHOLD}·0점 {CLASSIFIER_WIDE_THRESHOLD}):")
    for label, (n, r, b) in by.items():
        print(f"  {label:14s} {n:3d}개: {r / n:.0%} → {b / n:.0%}")
    if a.show:
        print("놓친 사기:")
        for p, t in sorted(misses):
            print(f"  {p:.2f}  {t}")
        print("정상인데 주의 이상:")
        for p, both, rule, t in sorted(falses, reverse=True):
            print(f"  {p:.2f}  {both} (규칙만 {rule})  {t}")


def _risk(text: str, clf, th: float, wide: float) -> str:
    from app import services

    services.cache.clear()
    services.classifier = clf
    text_check.CLASSIFIER_THRESHOLD = th
    text_check.CLASSIFIER_WIDE_THRESHOLD = wide
    services.classifier_wide = wide <= 1
    return text_check.check_text(CheckTextRequest(text=text)).risk


if __name__ == "__main__":
    main()
