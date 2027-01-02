"""자체 AI 모델 파일(model.onnx, 약 110MB)을 Hugging Face에서 받아 app/models/scam_clf/에 둠

- GitHub 파일 크기 한도(100MB)를 넘어 저장소에는 없음. 없어도 서버는 규칙만으로 동작함
- 받은 파일의 SHA-256이 아래 값과 다르면 쓰지 않음. 모델을 바꾸면 이 값도 바꿈

    uv run python ml/fetch_model.py
"""

import argparse
import hashlib
import urllib.request
from pathlib import Path

SHA256 = "51a5d30cf68113c6f8c3558a32bb57b6117f1fd2d3791e98c399ed38f72209e9"
OUT = Path(__file__).resolve().parents[1] / "app" / "models" / "scam_clf" / "model.onnx"


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default="gusean/scam-shield-kcelectra", help="Hugging Face 저장소 (계정/이름)")
    repo = ap.parse_args().repo
    if OUT.exists() and digest(OUT) == SHA256:
        print("이미 있습니다:", OUT)
        return
    part = OUT.with_suffix(".part")
    print("내려받는 중 (약 110MB)")
    try:
        urllib.request.urlretrieve(f"https://huggingface.co/{repo}/resolve/main/model.onnx", part)
        if digest(part) != SHA256:
            raise SystemExit("받은 파일이 다릅니다 (SHA-256 불일치). 쓰지 않고 지웁니다")
        part.replace(OUT)
    finally:
        part.unlink(missing_ok=True)
    print("저장:", OUT)


if __name__ == "__main__":
    main()
