"""사기 문장 분류 모델(KcELECTRA-base, 정상/사기 2갈래) 학습·검증·내보내기.

서버에는 학습 도구(torch·transformers)를 넣지 않음. 이 스크립트는 개발 PC에서만 돌리고,
결과물(int8 ONNX + tokenizer.json + config.json + 예시 벡터, 약 115MB)만 app/models/scam_clf/에 넣어
서버가 onnxruntime으로 읽음

    # 파일 단위로 나눠 교차 검증 (같은 파일 문장끼리 비슷하므로 섞어 나누면 점수가 부풀려짐)
    python ml/train_classifier.py --cv        (CPU로 약 30분)
    # 전체로 학습해 내보내기
    python ml/train_classifier.py --export

필요한 것: torch, transformers, onnx, onnxruntime, scikit-learn (서버 의존성과 별개)
데이터: eval/**/*.tsv (URL 목록 제외)와 학습 전용 보강 문장 ml/train_extra.tsv (--spam이면 ml/train_spam.tsv도)
첫 칸이 normal이면 정상, 그 밖(phishing·impersonation·secondhand·spam)은 사기. --spam이면 spam을 따로 3번째 갈래로.
학습 전에 서버와 같은 방식으로 번호를 가리고, 규칙과 같은 글 정리(rule_view: 기호 빼기·띄어 쓴 글자 붙이기)를 함
짧은 잡담 한두 줄 뒤에 문장을 붙인 여러 줄 대화도 같은 라벨로 넣음 (128토큰 안쪽 대화는 서버가 통째로 보므로)
"""

import argparse
import gc
import glob
import hashlib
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
from variants import loose_space  # noqa: E402

from app.detection.context import rule_view  # noqa: E402
from app.detection.masking import mask_text  # noqa: E402

OUT = ROOT / "app" / "models" / "scam_clf"
EXTRA = ROOT / "ml" / "train_extra.tsv"
SPAM = ROOT / "ml" / "train_spam.tsv"
LABELS = ["normal", "scam"]  # --spam이면 "spam"이 붙음
MAX_LEN = 128
SEED = 42
# 학습 설정 (명령줄에서 바꿀 수 있음). 기본값이 서버 모델의 설정임. 다른 설정을 시험한 결과는 docs/model.md
CFG = {
    # songys/Chatbot_data(MIT) 일상 대화 중 정상 문장으로 넣을 수 (0이면 안 넣음). ml/fetch_data.py로 받아 둬야 함
    "chatbot": 4000,
    # 정답을 0/1 대신 0.05/0.95로 둔다(label smoothing). 0이면 끔
    "smooth": 0.0,
    # 사기·정상 갈래 크기에 반비례해 손실 무게를 줄지
    "weighted": True,
    "base": "beomi/KcELECTRA-base",
    # 짧은 말 여럿을 이은 대화 조각을 몇 개 넣을지 (3분의 2는 정상 말끼리, 나머지는 잡담 + 사기 문장)
    # 문장 하나는 한 번만 씀. 되풀이하면 외워서 정상 문장까지 사기로 확신함
    "conversations": 600,
    # 규칙과 같은 글 정리(rule_view)를 학습·판정 양쪽에 쓸지 (config.json의 normalize로 서버에 전달)
    "normalize": False,
    # 띄어쓰기가 어긋난 사본을 몇 개 넣을지. 사기·정상을 원래 비율대로 넣어 띄어쓰기 자체를 사기로 보지 않게 함
    "spacing": 0,
    # 스팸(도박·성인·불법 대출 광고)을 3번째 갈래로 배울지.
    # 기본 끔: 정상 홍보 문자와 모임 회비·나눔 이야기까지 정상이 아니라고 봐서 관문에서 떨어짐 (docs/model.md)
    "spam": False,
}


def model_text(text: str) -> str:
    """서버(app/ai/classifier.py model_text)와 같은 꼴: 번호를 가리고 규칙과 같은 정리를 함"""
    masked = mask_text(text)
    return rule_view(masked) if CFG["normalize"] else masked


def label_of(name: str) -> int:
    return 0 if name == "normal" else 2 if name == "spam" and CFG["spam"] else 1


def load() -> tuple[list[str], np.ndarray, list[str]]:
    seen: set[str] = set()
    texts, labels, groups = [], [], []
    raws: list[str] = []  # 글 정리를 하기 전 원문 (띄어쓰기 사본을 만들 때 씀)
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
            # 운영 신고(eval/reported.tsv)는 근접 중복 묶음 단위로 반만 학습하고 나머지 반은 관문(ml/gate.py)에 남김
            if Path(f).name == "reported.tsv" and split_of(parts[-1]) == "test":
                continue
            seen.add(parts[-1])
            raws.append(parts[-1])
            texts.append(model_text(parts[-1]))
            labels.append(label_of(parts[0]))
            groups.append(Path(f).stem)
    # 학습 전용 보강 문장. 교차 검증에서 한 묶음에 몰리지 않게 '# ---' 갈래마다 다른 그룹으로 둠
    section = 0
    for extra_file in (EXTRA, SPAM) if CFG["spam"] else (EXTRA,):
        for line in extra_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("# ---") or line.startswith("# 학습 전용 스팸"):
                section += 1
            if not line or line.startswith("#"):
                continue
            label, text = line.split("\t", 1)
            text = text.replace("\\n", "\n")  # 여러 줄 문자는 \n으로 적어 둠
            if text in seen:
                continue
            seen.add(text)
            raws.append(text)
            texts.append(model_text(text))
            labels.append(label_of(label))
            groups.append(f"extra{section}")
    if CFG["chatbot"]:
        sys.path.insert(0, str(ROOT / "ml"))
        from external import chatbot_normals, cluster_key, korean_message

        # 평가 문장과 뼈대가 같은 문장은 학습에서 뺌 (평가가 부풀려지지 않게)
        held = {cluster_key(t) for _, _, t in korean_message()}
        pool = [t for t in chatbot_normals() if cluster_key(t) not in held and t not in seen]
        random.Random(SEED).shuffle(pool)
        for i, t in enumerate(pool[: CFG["chatbot"]]):
            seen.add(t)
            raws.append(t)
            texts.append(model_text(t))
            labels.append(0)
            groups.append(f"chatbot{i % 6}")
    # 대화 조각: 서버가 대화의 짧은 줄을 이어 보는 것(app/ai/classifier.py _join_pieces)과 같은 꼴.
    # 그룹은 끝 문장의 그룹을 따름
    rnd = random.Random(SEED)
    rows = [r for r in zip(texts, labels, groups, strict=True) if len(r[0]) <= 45 and "\n" not in r[0]]
    chat = [r for r in rows if r[1] == 0]
    scam = [r for r in rows if r[1] == 1]
    rnd.shuffle(chat)
    rnd.shuffle(scam)
    for i in range(CFG["conversations"]):
        tail = scam.pop() if i % 3 == 2 and scam else None
        need = rnd.randint(1, 2) if tail else rnd.randint(2, 4)
        if len(chat) < need:
            break
        parts = [chat.pop() for _ in range(need)] + ([tail] if tail else [])
        texts.append(" ".join(p[0] for p in parts))
        labels.append(parts[-1][1])
        groups.append(parts[-1][2])
    # 띄어쓰기 사본: 조금 어긋난 것부터 많이 어긋난 것까지 섞음. 그룹은 원문을 따라 검증 쪽으로 새지 않음
    # 관문의 변형(씨앗 0)과 겹치지 않게 다른 씨앗을 씀
    picked = random.Random(SEED).sample(range(len(raws)), min(CFG["spacing"], len(raws)))
    for n, i in enumerate(picked):
        # 서버는 모델에 넣기 전에 rule_view로 한 글자씩 띄운 말을 붙이므로, 사본도 그 뒤의 꼴로 배움
        texts.append(rule_view(mask_text(loose_space(raws[i], (0.1, 0.2, 0.3)[n % 3], seed=SEED))))
        labels.append(labels[i])
        groups.append(groups[i])
    return texts, np.array(labels), groups


def save_state(path: Path, **state) -> None:
    """중간 저장. 쓰다가 꺼져도 앞의 저장이 남게 다른 이름으로 쓴 뒤 바꿈"""
    tmp = path.with_suffix(".tmp")
    torch.save(state, tmp)
    tmp.replace(path)


def train(texts: list[str], labels: np.ndarray, epochs: int = 3, seed: int = SEED, ckpt: Path | None = None):
    """ckpt를 주면 50묶음마다 그 파일에 저장하고, 같은 데이터·설정의 저장이 있으면 거기서 이어서 함"""
    torch.manual_seed(seed)
    random.seed(seed)
    tok = AutoTokenizer.from_pretrained(CFG["base"])
    model = AutoModelForSequenceClassification.from_pretrained(CFG["base"], num_labels=len(LABELS))
    # foreach=False: 속도는 비슷하고 메모리를 덜 씀
    opt = torch.optim.AdamW(model.parameters(), lr=5e-5, weight_decay=0.01, foreach=False)
    # 정상 문장이 더 많아도 사기 쪽 손실이 묻히지 않게 갈래 크기에 반비례해 무게를 줌
    # 정상 대 '정상 아님'(사기+스팸)을 반반으로 맞춤 (2갈래 때와 같은 균형)
    # 갈래마다 따로 맞추면 수가 적은 스팸이 14배 무게를 받아 정상 쪽 경계가 무너짐
    counts = np.bincount(labels, minlength=len(LABELS))
    normal, other = max(counts[0], 1), max(counts[1:].sum(), 1)
    w = [len(labels) / (2 * normal)] + [len(labels) / (2 * other)] * (len(LABELS) - 1)
    weight = torch.tensor(w, dtype=torch.float32) if CFG["weighted"] else None
    idx = list(range(len(texts)))
    steps = epochs * ((len(idx) + 31) // 32)
    # 앞 10%는 학습률을 천천히 올리고(warmup), 그 뒤로는 0까지 곧게 내림
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / (0.1 * steps)) * max(0.0, 1 - s / steps)
    )
    key = hashlib.sha256(
        json.dumps([texts, np.asarray(labels).tolist(), epochs, seed, CFG], ensure_ascii=False).encode()
    ).hexdigest()
    at = None
    if ckpt and ckpt.exists():
        # 직접 만든 파일만 읽음. mmap: 통째로 올리지 않아 메모리를 덜 씀
        at = torch.load(ckpt, weights_only=False, mmap=True)
        if at["key"] != key:
            raise SystemExit(f"데이터나 설정이 다른 중간 저장입니다. 지우고 다시 실행하세요: {ckpt}")
        model.load_state_dict(at["model"])
        opt.load_state_dict(at["opt"])
        # 그대로 두면 저장 파일을 계속 붙잡고 있으므로 복사해 둠
        for st in opt.state.values():
            st.update({k: v.clone() for k, v in st.items() if torch.is_tensor(v)})
        sched.load_state_dict(at["sched"])
        print(f"  이어서 시작: epoch {at['ep'] + 1}, {at['n']}묶음 뒤", flush=True)
    model.train()
    for ep in range(at["ep"] if at else 0, epochs):
        if at:
            idx = at["idx"]
        else:
            random.shuffle(idx)
        # 길이가 비슷한 문장끼리 묶어 빈칸(padding)을 줄임: 256개씩 길이로 정렬한 뒤 32개씩 자르고, 묶음 순서는 섞음
        batches = []
        for g in range(0, len(idx), 256):
            chunk = sorted(idx[g : g + 256], key=lambda j: len(texts[j]))
            batches += [chunk[i : i + 32] for i in range(0, len(chunk), 32)]
        random.shuffle(batches)
        total, done = 0.0, 0
        if at:
            batches, total, done = at["batches"], at["total"], at["n"]
            random.setstate(at["random"])
            torch.set_rng_state(at["torch"].clone())
            # 저장 파일을 놓아야 윈도우에서 다음 저장이 덮어쓸 수 있음
            at = None
            gc.collect()
        for n, b in enumerate(batches[done:], done + 1):
            # 8개씩 나눠 계산하고 기울기를 더함. 결과는 32개를 한 번에 볼 때와 같고 메모리는 덜 씀
            target = torch.tensor(labels[b])
            denom = weight[target].sum() if weight is not None else len(b)
            for i in range(0, len(b), 8):
                part = b[i : i + 8]
                enc = tok(
                    [texts[j] for j in part], truncation=True, max_length=MAX_LEN, padding=True, return_tensors="pt"
                )
                loss = torch.nn.functional.cross_entropy(
                    model(**enc).logits,
                    target[i : i + 8],
                    weight=weight,
                    label_smoothing=CFG["smooth"],
                    reduction="sum",
                )
                loss = loss / denom
                loss.backward()
                total += loss.item() * len(b)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad()
            if n % 50 == 0:
                print(f"    {n}/{len(batches)}", flush=True)
                if ckpt:
                    save_state(
                        ckpt,
                        key=key,
                        model=model.state_dict(),
                        opt=opt.state_dict(),
                        sched=sched.state_dict(),
                        ep=ep,
                        n=n,
                        total=total,
                        idx=idx,
                        batches=batches,
                        random=random.getstate(),
                        torch=torch.get_rng_state(),
                    )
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
    """사기 확률로 측정. 스팸 문장은 빼고 (사기·정상만)"""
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
    # 기본(seed 42)은 늘 같은 분할. 다른 seed를 주면 파일을 섞어 다르게 나누고 모델 초기값도 바꿈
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
    # 문장별 '처음 본 상태' 확률. ml/eval_pipeline.py가 규칙과 합친 최종 판정을 잴 때 씀 (git에는 넣지 않음)
    oof = {t: round(float(x), 4) for t, x in zip(texts, p, strict=True)}
    (ROOT / "ml" / f"cv_oof{suffix}.json").write_text(json.dumps(oof, ensure_ascii=False), encoding="utf-8")


def check_quantized(fp32: Path, int8: Path, tok, texts: list[str]) -> None:
    """양자화 전후 확률을 비교함. 크게 다르면 경고 (서버 CPU에서는 deploy/check_model.ps1로 봄)"""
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
    """학습한 사기 문장과 그 벡터(서버와 같은 int8 모델로 계산)를 남김. 사용자 LLM에 '비슷한 예시'로 붙임"""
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
    # 몇 시간 걸리므로 중간에 꺼져도 같은 명령으로 이어서 할 수 있게 저장해 둠 (약 1.3GB, 다 내보내면 지움)
    ckpt = ROOT / "ml" / "data" / f"{out.name}_ckpt.pt"
    ckpt.parent.mkdir(parents=True, exist_ok=True)
    tok, model = train(texts, y, seed=seed, ckpt=ckpt)
    out.mkdir(parents=True, exist_ok=True)
    enc = tok(["예시 문장"], return_tensors="pt")
    fp32 = out / "model_fp32.onnx"
    # 바탕 모델에 따라 token_type_ids가 없을 수 있음 (서버는 모델이 받는 입력만 넣음)
    names = [n for n in ("input_ids", "attention_mask", "token_type_ids") if n in enc]

    class WithVector(torch.nn.Module):
        """logits와 함께 마지막 층 [CLS] 벡터(문장 벡터)를 냄. 서버가 비슷한 사기 문장을 찾는 데 씀"""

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
    # reduce_range: 가중치를 7비트로 줄임. AVX-VNNI가 없는 CPU(운영 VM은 AVX2뿐)에서는 int8 곱셈 결과가 넘쳐(포화)
    # 확률이 엉뚱하게 나옴 (개발 PC에서 0.95인 사기 문장이 VM에서 0.01)
    quantize_dynamic(
        str(fp32), str(out / "model.onnx"), weight_type=QuantType.QInt8, reduce_range=True, per_channel=True
    )
    # 다시 양자화할 수 있게 원본(fp32)은 저장소 밖(ml/data/)에 남김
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
        f"대화 조각 {CFG['conversations']}개, 띄어쓰기 사본 {CFG['spacing']}개. "
        "번호를 가리고 규칙과 같은 글 정리(rule_view)를 한 뒤\n"
        f"- label smoothing {CFG['smooth']}, 무게 {CFG['weighted']}, 최대 {MAX_LEN}토큰, "
        "int8 양자화 ONNX(7비트 가중치)\n"
        f"- 출력: logits[{', '.join(LABELS)}], embedding(문장 벡터). config.json에 갈래·글 정리 방식, "
        "examples.npz·json에 학습한 사기 문장과 벡터\n"
        "- model.onnx는 GitHub 파일 크기 한도(100MB)를 넘어 저장소에 넣지 않음. "
        "`deploy/upload.ps1`이 서버로 복사함\n"
        "- 다시 만들기: `python ml/train_classifier.py --export` (CPU 약 1시간 반~3시간). "
        "바탕 모델 라이선스는 Hugging Face에서 확인\n",
        encoding="utf-8",
    )
    ckpt.unlink(missing_ok=True)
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
    ap.add_argument("--spacing", type=int, default=CFG["spacing"], help="띄어쓰기가 어긋난 사본 수")
    ap.add_argument("--normalize", action=argparse.BooleanOptionalAction, default=CFG["normalize"])
    ap.add_argument("--spam", action=argparse.BooleanOptionalAction, default=CFG["spam"])
    a = ap.parse_args()
    CFG.update(
        chatbot=a.chatbot,
        smooth=a.smooth,
        base=a.base,
        weighted=a.weighted,
        conversations=a.conversations,
        spacing=a.spacing,
        normalize=a.normalize,
        spam=a.spam,
    )
    if a.spam:
        LABELS.append("spam")
    if a.cv:
        cv(a.folds, a.seed)
    if a.export:
        export(Path(a.out), a.seed)
