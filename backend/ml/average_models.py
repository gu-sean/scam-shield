"""같은 바탕·같은 seed로 학습한 두 모델의 가중치를 평균해 새 후보를 만듦 (CPU 1분)

    python ml/average_models.py ml/data/<지금 모델>_fp32.onnx ml/data/<새 모델>_fp32.onnx --out ml/data/cand_avg

새 문장을 넣어 다시 학습한 모델은 새 유형을 잘 잡는 대신 정상 문장까지 사기로 확신하기 쉬움
지금 모델과 평균하면 재현율은 대부분 남고 오탐은 지금 수준으로 돌아옴 (docs/model.md)
반반이 관문에 걸리면 --old-weight로 지금 모델의 비중을 바꿔 봄
양자화 전 원본(fp32)끼리만 평균할 수 있음. 토크나이저는 새 모델 폴더의 것을 씀
"""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import onnx
from onnx import numpy_helper
from onnxruntime.quantization import QuantType, quantize_dynamic


def weights(model: onnx.ModelProto) -> list[onnx.TensorProto]:
    return [i for i in model.graph.initializer if i.data_type == onnx.TensorProto.FLOAT and np.prod(i.dims) > 1]


def pairs(old: onnx.ModelProto, new: onnx.ModelProto) -> list[tuple[onnx.TensorProto, onnx.TensorProto]]:
    """이름이 같은 것끼리, 내보낼 때 번호가 붙은 것(onnx::MatMul_123)은 순서대로 짝지음"""
    named = {i.name.removeprefix("m."): i for i in weights(old) if "::" not in i.name}
    numbered = iter([i for i in weights(old) if "::" in i.name])
    out = []
    for b in weights(new):
        a = next(numbered, None) if "::" in b.name else named.get(b.name.removeprefix("m."))
        if a is None or list(a.dims) != list(b.dims):
            raise SystemExit(f"짝이 맞지 않음: {b.name} (바탕 모델이 다른지 확인)")
        out.append((a, b))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("old", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--old-weight", type=float, default=0.5, help="지금 모델의 비중 (0~1, 기본 반반)")
    a = ap.parse_args()
    if not 0 < a.old_weight < 1:
        raise SystemExit("--old-weight는 0과 1 사이")

    old, new = onnx.load(str(a.old)), onnx.load(str(a.new))
    for x, y in pairs(old, new):
        p, q = numpy_helper.to_array(x), numpy_helper.to_array(y)
        cos = float((p * q).sum() / np.sqrt((p * p).sum() * (q * q).sum()))
        if cos < 0.9:  # 바탕이나 seed가 다르면 평균이 뜻을 잃음
            raise SystemExit(f"가중치가 너무 다름: {y.name} (코사인 {cos:.2f})")
        y.CopyFrom(numpy_helper.from_array((a.old_weight * p + (1 - a.old_weight) * q).astype(np.float32), y.name))

    a.out.mkdir(parents=True, exist_ok=True)
    fp32 = a.out.parent / f"{a.out.name}_fp32.onnx"
    onnx.save(new, str(fp32))
    # 양자화 설정은 train_classifier.export와 같아야 함 (운영 VM은 AVX2뿐)
    quantize_dynamic(
        str(fp32), str(a.out / "model.onnx"), weight_type=QuantType.QInt8, reduce_range=True, per_channel=True
    )
    src = a.new.parent / a.new.name.removesuffix("_fp32.onnx")
    shutil.copy(src / "tokenizer.json", a.out / "tokenizer.json")
    # normalize: 기호·띄어쓰기로 비튼 글을 규칙과 같은 방식으로 되돌린 뒤 모델에 넣음
    config = {"labels": ["normal", "scam"], "normalize": "rule_view"}
    (a.out / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    (a.out / "README.md").write_text(
        "# 사기 문장 분류 모델\n\n"
        f"- `ml/average_models.py`로 `{a.old.name}`과 `{a.new.name}`을 "
        f"{a.old_weight:.0%}·{1 - a.old_weight:.0%}로 평균, int8 ONNX(7비트 가중치)\n"
        "- 바탕: `beomi/KcELECTRA-base` (MIT). 학습·평가·교체 방법은 docs/model.md\n"
        "- model.onnx는 GitHub 파일 크기 한도(100MB)를 넘어 저장소에 넣지 않음. `deploy/upload.ps1`이 서버로 복사함\n",
        encoding="utf-8",
    )
    print("만듦:", a.out)


if __name__ == "__main__":
    main()
