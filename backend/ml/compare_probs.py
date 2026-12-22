"""모델 확률을 문장마다 한 줄씩 찍는다. 개발 PC와 운영 VM 컨테이너에서 같은 값이 나오는지 비교하는 데 쓴다.

    python ml/compare_probs.py <모델 폴더> <라벨<TAB>본문 tsv>

int8 양자화 모델은 CPU 명령어(AVX2·VNNI)에 따라 값이 달라질 수 있다 (2026-12-18 사고: PC 0.95 → VM 0.01).
deploy/check_model.ps1이 이 스크립트를 양쪽에서 돌려 비교한다. 서버 이미지에 있는 것(onnxruntime·tokenizers)만 쓴다.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, ".")

from app.classifier import ScamClassifier  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402


def main() -> None:
    model_dir, tsv = Path(sys.argv[1]), Path(sys.argv[2])
    clf = ScamClassifier(model_dir)
    for line in tsv.read_text(encoding="utf-8").splitlines():
        if "\t" not in line or line.startswith("#"):
            continue
        print(f"{clf.scam_probability(mask_text(line.split(chr(9), 1)[1])):.4f}")


if __name__ == "__main__":
    main()
