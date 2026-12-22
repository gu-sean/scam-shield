"""사기 문장 분류 모델(KcELECTRA-base, 정상/사기/스팸 3갈래) 학습·검증·내보내기.

서버에는 학습 도구(torch·transformers)를 넣지 않는다. 이 스크립트는 개발 PC에서만 돌리고,
결과물(int8 ONNX + tokenizer.json + config.json + 예시 벡터, 약 115MB)만 app/models/scam_clf/에 넣어
서버가 onnxruntime으로 읽는다.

    # 파일 단위로 나눠 교차 검증 (같은 파일 문장끼리 비슷하므로 섞어 나누면 점수가 부풀려진다)
    python ml/train_classifier.py --cv        (CPU로 약 30분)
    # 전체로 학습해 내보내기
    python ml/train_classifier.py --export

필요한 것: torch, transformers, onnx, onnxruntime, scikit-learn (서버 의존성과 별개)
데이터: eval/**/*.tsv (URL 목록 제외)와 학습 전용 보강 문장 ml/train_extra.tsv (--spam이면 ml/train_spam.tsv도).
첫 칸이 normal이면 정상, 그 밖(phishing·impersonation·secondhand·spam)은 사기. --spam이면 spam을 따로 3번째 갈래로.
학습 전에 서버와 같은 방식으로 번호를 가리고, 규칙과 같은 글 정리(rule_view: 기호 빼기·띄어 쓴 글자 붙이기)를 한다.
짧은 잡담 한두 줄 뒤에 문장을 붙인 여러 줄 대화도 같은 라벨로 넣는다 (128토큰 안쪽 대화는 서버가 통째로 보므로).
"""

import argparse
import glob
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.model_selection import GroupKFold
from transformers import AutoModelForSequenceClassification, AutoTokenizer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from external import split_of  # noqa: E402

from app.detection.masking import mask_text  # noqa: E402
from app.detection.text_rules import rule_view  # noqa: E402

BASE = "monologg/koelectra-small-v3-discriminator"
OUT = ROOT / "app" / "models" / "scam_clf"
EXTRA = ROOT / "ml" / "train_extra.tsv"
SPAM = ROOT / "ml" / "train_spam.tsv"
LABELS = ["normal", "scam"]  # --spam이면 "spam"이 붙는다
MAX_LEN = 128
SEED = 42
# 학습 설정 (명령줄에서 바꿀 수 있음). 기본값은 지금 서버 모델을 만든 설정이다 (2026-12-18, KcELECTRA-base).
# 다른 후보와 비교한 결과는 docs/development.md '자체 분류 모델'.
# 예전 작은 모델: --base monologg/koelectra-small-v3-discriminator --chatbot 0 --no-weighted
CFG = {
    # songys/Chatbot_data(MIT) 일상 대화 중 정상 문장으로 넣을 수 (0이면 안 넣음). ml/fetch_data.py로 받아 둬야 한다
    "chatbot": 4000,
    # 정답을 0/1 대신 0.05/0.95로 둔다(label smoothing). 0이면 끔
    "smooth": 0.0,
    # 사기·정상 갈래 크기에 반비례해 손실 무게를 줄지
    "weighted": True,
    "base": "beomi/KcELECTRA-base",
    # 짧은 잡담 뒤에 문장을 붙인 여러 줄 대화를 몇 개 넣을지. 기본 0:
    # 1500개 넣은 3갈래 후보는 같은 문장을 되풀이해 배운 탓인지 정상 문장 몇 개를 0.99로 확신했다 (관문 실패)
    "conversations": 0,
    # 규칙과 같은 글 정리(rule_view)를 학습·판정 양쪽에 쓸지 (config.json의 normalize로 서버에 전달)
    "normalize": False,
    # 스팸(도박·성인·불법 대출 광고)을 3번째 갈래로 배울지. 기본 끔:
    # 2026-12 시험에서 3갈래 후보 3개가 모두 관문 실패. 광고 말투를 배우면서 정상 홍보 문자
    # ("헬스장 이벤트 등록 시 증정")와 모임 회비·나눔 같은 돈 이야기까지 정상이 아니라고 봤고
    # (새 문장 오탐 1.4%→4~5%), 시작값을 바꿔도 같은 문장이 걸렸다.
    # 스팸 확률을 위험에서 빼면 이번엔 불법 대출·현금화 광고를 놓쳤다. docs/development.md 참고
    "spam": False,
}


def model_text(text: str) -> str:
    """서버(app/classifier.py model_text)와 같은 꼴: 번호를 가리고 규칙과 같은 정리를 한다"""
    masked = mask_text(text)
    return rule_view(masked) if CFG["normalize"] else masked


def label_of(name: str) -> int:
    return 0 if name == "normal" else 2 if name == "spam" and CFG["spam"] else 1


def load() -> tuple[list[str], np.ndarray, list[str]]:
    seen: set[str] = set()
    texts, labels, groups = [], [], []
    for f in sorted(glob.glob(str(ROOT / "eval" / "**" / "*.tsv"), recursive=True)):
        if "urls" in Path(f).parts:
            continue
        for line in open(f, encoding="utf-8"):
            line = line.rstrip("\n")
            if not line or line.startswith("#"):
                continue
            parts = line.split("\t")
            if len(parts) < 2 or parts[-1] in seen:
                continue
            # 운영 신고(eval/reported.tsv)는 근접 중복 묶음 단위로 반만 학습하고 나머지 반은 관문(ml/gate.py)에 남긴다
            if Path(f).name == "reported.tsv" and split_of(parts[-1]) == "test":
                continue
            seen.add(parts[-1])
            texts.append(model_text(parts[-1]))
            labels.append(label_of(parts[0]))
            groups.append(Path(f).stem)
    # 학습 전용 보강 문장. 교차 검증에서 한 묶음에 몰리지 않게 '# ---' 갈래마다 다른 그룹으로 둔다
    section = 0
    for extra_file in (EXTRA, SPAM) if CFG["spam"] else (EXTRA,):
        for line in extra_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("# ---") or line.startswith("# 학습 전용 스팸"):
                section += 1
            if not line or line.startswith("#"):
                continue
            label, text = line.split("\t", 1)
            text = text.replace("\\n", "\n")  # 여러 줄 문자는 \n으로 적어 둔다
            if text in seen:
                continue
            seen.add(text)
            texts.append(model_text(text))
            labels.append(label_of(label))
            groups.append(f"extra{section}")
    if CFG["chatbot"]:
        sys.path.insert(0, str(ROOT / "ml"))
        from external import chatbot_normals, cluster_key, korean_message

        # 평가 문장과 뼈대가 같은 문장은 학습에서 뺀다 (평가가 부풀려지지 않게)
        held = {cluster_key(t) for _, _, t in korean_message()}
        pool = [t for t in chatbot_normals() if cluster_key(t) not in held and t not in seen]
        random.Random(SEED).shuffle(pool)
        for i, t in enumerate(pool[: CFG["chatbot"]]):
            seen.add(t)
            texts.append(model_text(t))
            labels.append(0)
            groups.append(f"chatbot{i % 6}")
    # 여러 줄 대화: 짧은 잡담(학습에 쓴 정상 문장 가운데 짧은 것) 한두 줄 + 문장 하나, 라벨은 그 문장의 라벨.
    # 그룹은 붙인 문장의 그룹을 따른다 (교차 검증에서 같은 문장이 학습·검증 양쪽에 들어가지 않게)
    rnd = random.Random(SEED)
    chat = [t for t, y in zip(texts, labels, strict=True) if y == 0 and len(t) <= 30 and "\n" not in t]
    base = [(t, y, g) for t, y, g in zip(texts, labels, groups, strict=True) if len(t) <= 120 and "\n" not in t]
    for t, y, g in rnd.sample(base, min(CFG["conversations"], len(base))) if chat else []:
        texts.append("\n".join([*rnd.sample(chat, rnd.randint(1, 2)), t]))
        labels.append(y)
        groups.append(g)
    return texts, np.array(labels), groups


def train(texts: list[str], labels: np.ndarray, epochs: int = 3, seed: int = SEED):
    torch.manual_seed(seed)
    random.seed(seed)
    tok = AutoTokenizer.from_pretrained(CFG["base"])
    model = AutoModelForSequenceClassification.from_pretrained(CFG["base"], num_labels=len(LABELS))
    opt = torch.optim.AdamW(model.parameters(), lr=5e-5, weight_decay=0.01)
    # 정상 문장이 더 많아도 사기 쪽 손실이 묻히지 않게 갈래 크기에 반비례해 무게를 준다
    # 정상 대 '정상 아님'(사기+스팸)을 반반으로 맞춘다 (2갈래 때와 같은 균형).
    # 갈래마다 따로 맞추면 수가 적은 스팸이 14배 무게를 받아 정상 쪽 경계가 무너졌다
    counts = np.bincount(labels, minlength=len(LABELS))
    normal, other = max(counts[0], 1), max(counts[1:].sum(), 1)
    w = [len(labels) / (2 * normal)] + [len(labels) / (2 * other)] * (len(LABELS) - 1)
    weight = torch.tensor(w, dtype=torch.float32) if CFG["weighted"] else None
    idx = list(range(len(texts)))
    steps = epochs * ((len(idx) + 31) // 32)
    # 앞 10%는 학습률을 천천히 올리고(warmup), 그 뒤로는 0까지 곧게 내린다
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / (0.1 * steps)) * max(0.0, 1 - s / steps)
    )
    model.train()
    for ep in range(epochs):
        random.shuffle(idx)
        # 길이가 비슷한 문장끼리 묶어 빈칸(padding)을 줄인다: 256개씩 길이로 정렬한 뒤 32개씩 자르고, 묶음 순서는 섞는다
        batches = []
        for g in range(0, len(idx), 256):
            chunk = sorted(idx[g : g + 256], key=lambda j: len(texts[j]))
            batches += [chunk[i : i + 32] for i in range(0, len(chunk), 32)]
        random.shuffle(batches)
        total = 0.0
        for b in batches:
            enc = tok([texts[j] for j in b], truncation=True, max_length=MAX_LEN, padding=True, return_tensors="pt")
            logits = model(**enc).logits
            loss = torch.nn.functional.cross_entropy(
                logits, torch.tensor(labels[b]), weight=weight, label_smoothing=CFG["smooth"]
            )
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item() * len(b)
        print(f"  epoch {ep + 1}: loss {total / len(idx):.4f}", flush=True)
    model.eval()
    return tok, model


@torch.no_grad()
def predict(tok, model, texts: list[str]) -> np.ndarray:
    probs = []
    for i in range(0, len(texts), 64):
        enc = tok(texts[i : i + 64], truncation=True, max_length=MAX_LEN, padding=True, return_tensors="pt")
        probs.append(torch.softmax(model(**enc).logits, -1)[:, 1].numpy())
    return np.concatenate(probs)


def report(y: np.ndarray, p: np.ndarray) -> dict:
    """사기 확률로 잰다. 스팸 문장은 빼고 (사기·정상만)"""
    keep = y != 2
    y, p = y[keep], p[keep]
    out = {}
    for t in (0.5, 0.7, 0.8, 0.9, 0.95):
        pred = p >= t
        out[t] = {
            "recall": float(pred[y == 1].mean()),
            "fpr": float(pred[y == 0].mean()),
        }
        print(f"  기준 {t:.2f}: 사기 재현율 {out[t]['recall']:.1%}, 정상 오탐 {out[t]['fpr']:.1%}")
    return out


def cv(folds: int, seed: int = SEED) -> None:
    texts, y, groups = load()
    print(f"문장 {len(texts)} (사기 {int((y == 1).sum())}, 스팸 {int((y == 2).sum())}, 정상 {int((y == 0).sum())})")
    p = np.zeros(len(texts))
    # 기본(seed 42)은 늘 같은 분할. 다른 seed를 주면 파일을 섞어 다르게 나누고 모델 초기값도 바꾼다
    # (수치가 분할 운인지 보려고)
    splitter = GroupKFold(n_splits=folds)
    if seed != SEED:
        splitter = GroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    for k, (tr, te) in enumerate(splitter.split(texts, y, groups)):
        t0 = time.time()
        print(f"fold {k + 1}/{folds}: 학습 {len(tr)}, 검증 {len(te)}", flush=True)
        tok, model = train([texts[i] for i in tr], y[tr], seed=seed)
        p[te] = predict(tok, model, [texts[i] for i in te])
        print(f"  {time.time() - t0:.0f}초", flush=True)
    print("교차 검증 (처음 보는 파일에 대한 점수):")
    res = report(y, p)
    suffix = "" if seed == SEED else f"_seed{seed}"
    result = json.dumps(res, ensure_ascii=False, indent=2)
    (ROOT / "ml" / f"cv_result{suffix}.json").write_text(result, encoding="utf-8")
    # 문장별 '처음 본 상태' 확률. ml/eval_pipeline.py가 규칙과 합친 최종 판정을 잴 때 쓴다 (git에는 넣지 않음)
    oof = {t: round(float(x), 4) for t, x in zip(texts, p, strict=True)}
    (ROOT / "ml" / f"cv_oof{suffix}.json").write_text(json.dumps(oof, ensure_ascii=False), encoding="utf-8")


def check_quantized(fp32: Path, int8: Path, tok, texts: list[str]) -> None:
    """양자화 전후 확률을 비교한다. 크게 다르면 경고 (서버 CPU에서도 같은 스크립트로 다시 볼 것: docs/development.md)"""
    import onnxruntime as ort

    sessions = [ort.InferenceSession(str(f), providers=["CPUExecutionProvider"]) for f in (fp32, int8)]
    names = {i.name for i in sessions[0].get_inputs()}
    worst = 0.0
    for t in random.Random(SEED).sample(texts, min(300, len(texts))):
        enc = tok([t], truncation=True, max_length=MAX_LEN, return_tensors="np")
        feed = {k: v.astype(np.int64) for k, v in enc.items() if k in names}
        p = []
        for sess in sessions:
            logits = sess.run(["logits"], feed)[0][0]
            e = np.exp(logits - logits.max())
            p.append(e[1] / e.sum())
        worst = max(worst, abs(p[0] - p[1]))
    print(f"양자화 전후 확률 차이 최대 {worst:.3f}" + ("  ← 크다, 확인 필요" if worst > 0.1 else ""))


def save_examples(out: Path, scam_texts: list[str]) -> None:
    """학습한 사기 문장과 그 벡터(서버와 같은 int8 모델로 계산)를 남긴다. 사용자 LLM에 '비슷한 예시'로 붙인다"""
    import onnxruntime as ort
    from tokenizers import Tokenizer

    sess = ort.InferenceSession(str(out / "model.onnx"), providers=["CPUExecutionProvider"])
    names = {i.name for i in sess.get_inputs()}
    tk = Tokenizer.from_file(str(out / "tokenizer.json"))
    tk.enable_truncation(MAX_LEN)
    tk.enable_padding(pad_id=tk.token_to_id("[PAD]") or 0)
    scam_texts = list(dict.fromkeys(scam_texts))
    vecs = []
    for i in range(0, len(scam_texts), 64):
        encs = tk.encode_batch(scam_texts[i : i + 64])
        feed = {
            "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
            "token_type_ids": np.array([e.type_ids for e in encs], dtype=np.int64),
        }
        v = sess.run(["embedding"], {k: a for k, a in feed.items() if k in names})[0]
        vecs.append(v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6))
    np.savez_compressed(out / "examples.npz", vectors=np.concatenate(vecs).astype(np.float16))
    (out / "examples.json").write_text(json.dumps(scam_texts, ensure_ascii=False), encoding="utf-8")
    print(f"예시 문장 {len(scam_texts)}개 벡터 저장")


def export(out: Path = OUT, seed: int = SEED) -> None:
    import onnx
    from onnxruntime.quantization import QuantType, quantize_dynamic

    texts, y, groups = load()
    tok, model = train(texts, y, seed=seed)
    out.mkdir(parents=True, exist_ok=True)
    enc = tok(["예시 문장"], return_tensors="pt")
    fp32 = out / "model_fp32.onnx"
    # 바탕 모델에 따라 token_type_ids가 없을 수 있다 (서버는 모델이 받는 입력만 넣는다)
    names = [n for n in ("input_ids", "attention_mask", "token_type_ids") if n in enc]

    class WithVector(torch.nn.Module):
        """logits와 함께 마지막 층 [CLS] 벡터(문장 벡터)를 낸다. 서버가 비슷한 사기 문장을 찾는 데 쓴다"""

        def __init__(self, m) -> None:
            super().__init__()
            self.m = m

        def forward(self, *inputs):
            res = self.m(**dict(zip(names, inputs, strict=True)), output_hidden_states=True)
            return res.logits, res.hidden_states[-1][:, 0]

    torch.onnx.export(
        WithVector(model),
        tuple(enc[n] for n in names),
        str(fp32),
        input_names=names,
        output_names=["logits", "embedding"],
        dynamic_axes={n: {0: "batch", 1: "seq"} for n in names} | {"logits": {0: "batch"}, "embedding": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    onnx.checker.check_model(str(fp32))
    # reduce_range: 가중치를 7비트로 줄인다. AVX-VNNI가 없는 CPU(운영 VM은 AVX2뿐)에서는 int8 곱셈 결과가 넘쳐(포화)
    # 확률이 엉뚱하게 나온다. 2026-12-18 KcELECTRA-base를 reduce_range 없이 올렸더니
    # 개발 PC에서 0.95인 사기 문장이 VM에서 0.01이었다
    quantize_dynamic(
        str(fp32), str(out / "model.onnx"), weight_type=QuantType.QInt8, reduce_range=True, per_channel=True
    )
    # 다시 양자화할 수 있게 원본(fp32)은 저장소 밖(ml/data/)에 남긴다
    keep = ROOT / "ml" / "data" / f"{out.name}_fp32.onnx"
    keep.parent.mkdir(parents=True, exist_ok=True)
    fp32.replace(keep)
    check_quantized(keep, out / "model.onnx", tok, texts)
    tok.backend_tokenizer.save(str(out / "tokenizer.json"))
    (out / "config.json").write_text(
        json.dumps(
            {
                "labels": LABELS,
                "normalize": "rule_view" if CFG["normalize"] else None,
                "embedding": True,
                "scam_score": "not_normal" if CFG["spam"] else None,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    save_examples(out, [t for t, lab, g in zip(texts, y, groups, strict=True) if lab == 1 and "\n" not in t])
    (out / "README.md").write_text(
        "# 사기 문장 분류 모델\n\n"
        f"- 바탕: `{CFG['base']}`, 학습: `ml/train_classifier.py --export`\n"
        f"- 학습 문장 {len(texts)}개 (사기 {int((y == 1).sum())}, 스팸 {int((y == 2).sum())}): "
        f"eval/·ml/train_extra.tsv{'·ml/train_spam.tsv' if CFG['spam'] else ''}의 합성 문장, "
        f"songys/Chatbot_data(MIT) 일상 대화 {CFG['chatbot']}개, "
        f"여러 줄 대화 {CFG['conversations']}개. 번호를 가리고 규칙과 같은 글 정리(rule_view)를 한 뒤\n"
        f"- label smoothing {CFG['smooth']}, 무게 {CFG['weighted']}, 최대 {MAX_LEN}토큰, "
        "int8 양자화 ONNX(7비트 가중치)\n"
        f"- 출력: logits[{', '.join(LABELS)}], embedding(문장 벡터). config.json에 갈래·글 정리 방식, "
        "examples.npz·json에 학습한 사기 문장과 벡터\n"
        "- model.onnx는 GitHub 파일 크기 한도(100MB)를 넘어 저장소에 넣지 않음. "
        "`deploy/upload.ps1`이 서버로 복사함\n"
        "- 다시 만들기: `python ml/train_classifier.py --export` (CPU 약 3시간). "
        "바탕 모델 라이선스는 Hugging Face에서 확인\n",
        encoding="utf-8",
    )
    print("내보냄:", out)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv", action="store_true")
    ap.add_argument("--folds", type=int, default=3)
    ap.add_argument("--export", action="store_true")
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--chatbot", type=int, default=CFG["chatbot"])
    ap.add_argument("--smooth", type=float, default=CFG["smooth"])
    ap.add_argument("--base", default=CFG["base"], help="바탕 모델 (Hugging Face 이름)")
    ap.add_argument("--weighted", action=argparse.BooleanOptionalAction, default=CFG["weighted"])
    ap.add_argument("--out", default=str(OUT), help="내보낼 폴더 (비교용 후보는 다른 폴더에)")
    ap.add_argument("--conversations", type=int, default=CFG["conversations"])
    ap.add_argument("--normalize", action=argparse.BooleanOptionalAction, default=CFG["normalize"])
    ap.add_argument("--spam", action=argparse.BooleanOptionalAction, default=CFG["spam"])
    a = ap.parse_args()
    CFG.update(
        chatbot=a.chatbot,
        smooth=a.smooth,
        base=a.base,
        weighted=a.weighted,
        conversations=a.conversations,
        normalize=a.normalize,
        spam=a.spam,
    )
    if a.spam:
        LABELS.append("spam")
    if a.cv:
        cv(a.folds, a.seed)
    if a.export:
        export(Path(a.out), a.seed)
