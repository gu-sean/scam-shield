"""자체 사기 문장 분류 모델 (KcELECTRA-base, int8 ONNX, 약 110MB).

LLM 키가 없을 때 애매한 메시지를 보는 보조 판정기다. 학습은 ml/train_classifier.py가 개발 PC에서 하고,
서버는 결과물(app/models/scam_clf)만 onnxruntime으로 읽는다. 외부로 아무것도 보내지 않아 비용이 없다.

합성 문장(약 4천 개)과 일상 대화(4천 개)로 학습해서 LLM보다 약하다. LLM 판정이 없을 때 점수를 올리는 데만 쓴다
('정상'으로 깎지 않음, 사용자 LLM 판정이 있으면 그쪽이 이김).
"""

import json
import logging
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parent / "models" / "scam_clf"
MAX_LEN = 128
# 규칙이 애매하다고 본 메시지(LLM에 물을 메시지)에서 이 확률 이상이면 '사기 쪽'으로 본다
CLASSIFIER_THRESHOLD = 0.85
# 규칙이 하나도 못 본 메시지(0점, 돈 요청 꼴도 없음)까지 모델이 볼 때의 문턱 (설정 SCAM_CLASSIFIER_WIDE).
# LLM 없이 규칙과 합친 최종 판정('주의' 이상), 공개 평가 데이터 Korean_message test(ml/eval_external.py, 학습에 안 씀):
#   정상 오탐 0.0%→0.9%, 돈·정보·사칭 사기 35.1%→54.7%, 도박·성인 광고 등 스팸 28.5%→30.9% (예전 KoELECTRA-small 대비)
# 직접 쓴 새 문장 두 묶음(ml/eval_fresh.py)에서는 98.3%·0.0%, 96.8%·0.0%지만
# 학습 문장과 같은 사람이 써서 부풀려진 값이다
CLASSIFIER_WIDE_THRESHOLD = 0.9
# 긴 글은 줄을 이만큼까지만 본다 (VM에서 줄 하나 약 80ms). 넘으면 뒤쪽(요구가 오는 쪽)을 남긴다
MAX_WINDOWS = 10
# 이보다 짧은 줄("네", "ㅋㅋ")은 보지 않는다
MIN_LINE_TOKENS = 4
# 줄마다 본 긴 글의 문턱 (합성 대화 평가: 0.9면 정상 오탐 3.4%, 0.95면 0%대)
LONG_TEXT_THRESHOLD = 0.95
# 3갈래 모델(정상/사기/스팸)에서 이 확률 이상이면 '광고·스팸 같음' 안내 (위험도는 올리지 않음)
SPAM_THRESHOLD = 0.9
# 비슷한 학습 사기 문장을 LLM 예시로 붙일 때 코사인 유사도 하한
SIMILAR_MIN = 0.8


@dataclass
class Analysis:
    scam: float
    spam: float = 0.0
    # 가장 사기 쪽인 구간의 문장 벡터 (정규화됨). 벡터를 내지 않는 모델이면 None
    vector: np.ndarray | None = field(default=None, repr=False)
    # 그 구간에서 스팸 확률이 사기 확률보다 큰지 (광고·스팸 안내를 붙일지 정할 때 씀)
    spam_top: bool = False


class ScamClassifier:
    def __init__(self, model_dir: Path = MODEL_DIR) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        opts = ort.SessionOptions()
        # 1GB VM에서 다른 요청을 막지 않게 스레드 하나만 쓴다 (짧은 문장 하나에 수 밀리초)
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(MAX_LEN)
        self.tokenizer.no_padding()
        self.pad_id = self.tokenizer.token_to_id("[PAD]") or 0
        # 모델 설명(config.json). 없으면 예전 2갈래 모델: logits[정상, 사기], 글 정리 없음, 벡터 없음
        cfg_path = model_dir / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        self.labels: list[str] = cfg.get("labels", ["normal", "scam"])
        self.normalize = cfg.get("normalize") == "rule_view"
        # "not_normal": 위험 판정에 1-정상 확률(사기+스팸)을 쓴다. 불법 대출·현금화 광고처럼 사기와 스팸 경계에
        # 있는 문장은 두 갈래에 확률이 나뉘어 사기만 보면 놓쳤다 (새 문장 평가에서 0.99→0.01)
        self.merge_spam = cfg.get("scam_score") == "not_normal"
        self.outputs = ["logits"] + (["embedding"] if cfg.get("embedding") else [])
        self.examples: list[str] = []
        self.example_vectors: np.ndarray | None = None
        if (model_dir / "examples.npz").exists():
            data = np.load(model_dir / "examples.npz")
            self.example_vectors = data["vectors"].astype(np.float32)
            self.examples = json.loads((model_dir / "examples.json").read_text(encoding="utf-8"))
        self._cache: OrderedDict[str, Analysis] = OrderedDict()

    def model_text(self, masked_text: str) -> str:
        """학습 때와 같은 꼴로 바꾼다 (3갈래 모델은 규칙과 같은 정리: 기호 빼기·띄어 쓴 글자 붙이기)"""
        if not self.normalize:
            return masked_text
        from app.detection.text_rules import rule_view

        return rule_view(masked_text)

    def analyze(self, masked_text: str) -> Analysis:
        """여러 줄 대화는 앞 128토큰만 보면 뒤에 오는 요구("여기로 입금해 주세요")를 놓친다.
        128토큰을 넘는 글은 줄마다 따로 보고 가장 높은 확률을 쓴다. 여러 줄을 한 구간으로 묶어 보면
        각각은 정상인 말이 섞여 사기처럼 보여서(합성 대화 평가에서 정상 오탐 6%→9%) 줄 단위로 나눈다.
        같은 글을 한 요청에서 여러 번 물어도(사기·스팸 확률, 비슷한 문장) 모델은 한 번만 돈다"""
        if (hit := self._cache.get(masked_text)) is not None:
            self._cache.move_to_end(masked_text)
            return hit
        windows = self.windows(self.model_text(masked_text))
        probs, vectors = self._run(windows)
        spam_col = probs[:, self.labels.index("spam")] if "spam" in self.labels else np.zeros(len(probs))
        risky = probs[:, 1] + spam_col if self.merge_spam else probs[:, 1]
        best = int(np.argmax(risky))
        result = Analysis(
            float(risky[best]),
            float(spam_col.max()),
            None if vectors is None else vectors[best],
            spam_top=bool(spam_col[best] > probs[best, 1]),
        )
        self._cache[masked_text] = result
        if len(self._cache) > 64:
            self._cache.popitem(last=False)
        return result

    def scam_probability(self, masked_text: str) -> float:
        return self.analyze(masked_text).scam

    def similar(self, analysis: Analysis, k: int = 3) -> list[str]:
        """학습에 쓴 사기 문장 가운데 가장 비슷한 것 (LLM에 예시로 붙임). 벡터가 없으면 빈 목록"""
        if analysis.vector is None or self.example_vectors is None:
            return []
        sims = self.example_vectors @ analysis.vector
        order = np.argsort(-sims)[:k]
        return [self.examples[i] for i in order if sims[i] >= SIMILAR_MIN]

    def is_windowed(self, text: str) -> bool:
        return len(self.windows(self.model_text(text))) > 1

    def windows(self, text: str) -> list[str]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) <= 1:
            return [text]
        sizes = [len(e.ids) for e in self.tokenizer.encode_batch(lines, add_special_tokens=False)]
        if sum(sizes) + len(lines) <= MAX_LEN - 2:  # [CLS]·[SEP]
            return [text]
        # 짧은 줄을 앞뒤 줄과 묶어 봤더니 정상 오탐이 오히려 늘었다 (6.8%→15.8%). 줄마다 따로 본다.
        # "네", "ㅋㅋ"처럼 아주 짧은 줄과 같은 줄은 한 번만·건너뛰고, 요구가 오는 뒤쪽부터 MAX_WINDOWS줄까지
        picked: list[str] = []
        for line, n in zip(reversed(lines), reversed(sizes), strict=True):
            if n >= MIN_LINE_TOKENS and line not in picked:
                picked.append(line)
                if len(picked) == MAX_WINDOWS:
                    break
        return picked[::-1] or [text]

    def _run(self, texts: list[str]) -> tuple[np.ndarray, np.ndarray | None]:
        """한 번에 묶어 계산한다. int8 동적 양자화는 묶음 전체로 범위를 잡아 혼자 볼 때와 0.01 안쪽으로 다를 수 있다.
        돌려주는 것: 갈래별 확률 [글 수, 갈래 수], 정규화한 문장 벡터 [글 수, 차원] 또는 None"""
        encs = self.tokenizer.encode_batch(texts)
        width = max(len(e.ids) for e in encs)

        def pad(rows: list[list[int]], fill: int = 0) -> np.ndarray:
            return np.array([r + [fill] * (width - len(r)) for r in rows], dtype=np.int64)

        feed = {
            "input_ids": pad([e.ids for e in encs], self.pad_id),
            "attention_mask": pad([e.attention_mask for e in encs]),
            "token_type_ids": pad([e.type_ids for e in encs]),
        }
        out = self.session.run(self.outputs, {k: v for k, v in feed.items() if k in self.inputs})
        logits = out[0]
        e = np.exp(logits - logits.max(axis=1, keepdims=True))
        probs = e / e.sum(axis=1, keepdims=True)
        if len(out) == 1:
            return probs, None
        v = out[1].astype(np.float32)
        return probs, v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-6)

    def _probabilities(self, texts: list[str]) -> np.ndarray:
        """글마다 사기 확률 (평가 스크립트용)"""
        return self._run(texts)[0][:, 1]

    def _probability(self, masked_text: str) -> float:
        return float(self._probabilities([masked_text])[0])


def load_classifier() -> ScamClassifier | None:
    """모델 파일이 없거나 읽지 못하면 None (분류 단계를 건너뛴다)."""
    if not (MODEL_DIR / "model.onnx").exists():
        log.info("사기 분류 모델 없음: %s", MODEL_DIR)
        return None
    try:
        return ScamClassifier()
    except Exception as e:  # 모델 파일이 깨졌어도 서버는 떠야 한다
        log.warning("사기 분류 모델을 읽지 못함: %s", type(e).__name__)
        return None
