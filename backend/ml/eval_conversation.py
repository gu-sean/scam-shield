"""여러 줄 대화를 통째로 붙여넣었을 때도 잡는지 잰다.

확장은 메신저를 자동으로 읽지 않고, 사용자가 드래그하거나 붙여넣은 글을 검사한다. 대화를 길게 붙이면
사기 문장이 일상 대화 뒤나 사이에 묻힌다. 새 문장 묶음(ml/fresh_test*.tsv, 학습에 안 씀)의 정상 문장을
앞뒤 잡담으로 써서 대화를 만든다 (합성).

    uv run python ml/eval_conversation.py [--model 폴더]
"""

import argparse
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ml"))

from eval_fresh import load_fresh  # noqa: E402
from eval_pipeline import run  # noqa: E402

from app.classifier import CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD, ScamClassifier  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402

# 대답·맞장구 (대화처럼 보이게 사이에 끼움)
REPLIES = ["네", "아 그래요?", "ㅇㅋ", "잠깐만요", "알겠어요", "헐 진짜?", "ㅋㅋㅋ", "음..", "네네", "어 왜?"]


def conversations(seed: int = 0) -> list[tuple[int, str, str]]:
    rows = load_fresh() + load_fresh(ROOT / "ml" / "fresh_test2.tsv")
    normals = [t for y, _, t in rows if y == 0]
    rnd = random.Random(seed)
    out = []
    for y, label, target in rows:
        for place in ("end", "middle"):
            before = rnd.sample(normals, rnd.randint(3, 6))
            lines = []
            for t in before:
                lines += [t, rnd.choice(REPLIES)]
            lines.append(target)
            if place == "middle":
                for t in rnd.sample(normals, rnd.randint(2, 4)):
                    lines += [rnd.choice(REPLIES), t]
            out.append((y, f"{label}/{place}", "\n".join(lines)))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=None)
    a = ap.parse_args()
    clf = ScamClassifier(Path(a.model)) if a.model else ScamClassifier()
    conv = conversations()
    n1 = sum(y for y, _, _ in conv)
    lens = sorted(len(clf.tokenizer.encode(mask_text(t), add_special_tokens=False).ids) for _, _, t in conv)
    print(f"대화 {len(conv)} (사기 포함 {n1}), 토큰 수 중앙값 {lens[len(lens) // 2]} (모델이 한 번에 보는 최대 128)")
    prob = [clf.scam_probability(mask_text(t)) for _, _, t in conv]
    for th in (0.85, 0.9):
        rec = sum(p >= th for (y, _, _), p in zip(conv, prob, strict=True) if y) / n1
        fpr = sum(p >= th for (y, _, _), p in zip(conv, prob, strict=True) if not y) / (len(conv) - n1)
        print(f"모델만 {th}: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    rows = [(y, t) for y, _, t in conv]
    for name, c, th, w in (
        ("규칙만", None, 1.0, 1.01),
        ("서버 설정", clf, CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD),
    ):
        rec, fpr = run(rows, c, th, w)
        print(f"{name}: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")
    for place in ("end", "middle"):
        sub = [(y, t) for y, k, t in conv if k.endswith(place)]
        rec, fpr = run(sub, clf, CLASSIFIER_THRESHOLD, CLASSIFIER_WIDE_THRESHOLD)
        print(f"  사기 문장 위치 {place}: 사기 재현율 {rec:.1%}, 정상 오탐 {fpr:.1%}")


if __name__ == "__main__":
    main()
