"""자체 사기 문장 분류 모델 (KcELECTRA-base, int8 ONNX, 약 110MB)

- LLM 판정이 없을 때 점수를 올리는 데만 씀 ('정상'으로 깎지 않음, 사용자 LLM 판정이 있으면 그쪽이 이김)
- 학습은 개발 PC(ml/train_classifier.py), 서버는 결과물(app/models/scam_clf)만 onnxruntime으로 읽음
- 외부로 아무것도 보내지 않음. 성능·학습·교체 방법은 docs/model.md.
"""

import json
import logging
import re
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

MODEL_DIR = Path(__file__).resolve().parents[1] / "models" / "scam_clf"
MAX_LEN = 128
# 규칙이 애매하다고 본 메시지(LLM에 물을 메시지)에서 이 확률 이상이면 '사기 쪽'으로 봄
CLASSIFIER_THRESHOLD = 0.85
# 규칙이 하나도 못 본 메시지(0점, 돈 요청 꼴도 없음)까지 모델이 볼 때의 문턱 (설정 SCAM_CLASSIFIER_WIDE)
CLASSIFIER_WIDE_THRESHOLD = 0.9
# 긴 글은 줄을 이만큼까지만 봄 (VM에서 줄 하나 약 80ms). 넘으면 뒤쪽(요구가 오는 쪽)을 남김
MAX_WINDOWS = 10
# 이보다 짧은 줄("네", "ㅋㅋ")은 보지 않음
MIN_LINE_TOKENS = 4
# 대화에서 이 길이 이하인 줄은 말을 끊어 보낸 조각으로 보고 이웃 조각과 이어 봄 (이은 길이는 CHAT_JOIN_TOKENS까지)
CHAT_PIECE_TOKENS = 12
CHAT_JOIN_TOKENS = 60
# 대답만 있는 줄. 이런 줄이 사이에 있으면 문자 한 통이 아니라 주고받은 대화로 봄
_REPLY = re.compile(
    r"(네+|넵|넹|예|응+|엉|어+|웅|아+|오+|음+|흠+|헐|헉|와+|ㅇㅇ?|ㅇㅋ|ㄴㄴ|ㄱㅅ|[ㅋㅎㅠㅜ]+|그래요?|그럼요?|맞아요?"
    r"|알겠어요?|알겠습니다|알았어요?|잠깐만요?|잠시만요?|진짜요?|정말요?|왜요?|좋아요?|아니요?|아뇨|감사합니다|감사해요"
    r"|고마워요?|오케이)"
    r"([\s.,?!~^ㅋㅎㅠㅜ]+(네|응|왜|진짜|정말|그래|그래요|요|감사합니다|알겠습니다))*[\s.,?!~^ㅋㅎㅠㅜ]*"
)
# 여러 구간으로 나눠 본 글의 문턱. 구간이 많을수록 하나쯤 높게 나오기 쉬워 한 문장일 때보다 높임
LONG_TEXT_THRESHOLD = 0.95
# 3갈래 모델(정상/사기/스팸)에서 이 확률 이상이면 '광고·스팸 같음' 안내 (위험도는 올리지 않음)
SPAM_THRESHOLD = 0.9
# 비슷한 학습 사기 문장을 LLM 예시로 붙일 때 코사인 유사도 하한
SIMILAR_MIN = 0.8
# 번호를 가릴 때 NFKC로 바뀐 자모(ㅋ U+314B → U+110F)를 되돌림
_JAMO = str.maketrans({unicodedata.normalize("NFKC", c): c for c in "ㅋㅎㅇㄴㄱㅅㅠㅜ"})


def is_reply(line: str) -> bool:
    return _REPLY.fullmatch(line.translate(_JAMO)) is not None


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
        # 1GB VM에서 다른 요청을 막지 않게 스레드 하나만 씀 (짧은 문장 하나에 수 밀리초)
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), opts, providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(MAX_LEN)
        self.tokenizer.no_padding()
        # 모델 설명(config.json). 없으면 2갈래: logits[정상, 사기], 글 정리 없음, 벡터 없음
        cfg_path = model_dir / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        self.labels: list[str] = cfg.get("labels", ["normal", "scam"])
        self.normalize = cfg.get("normalize") == "rule_view"
        # "not_normal": 위험 판정에 1-정상 확률(사기+스팸)을 씀. 불법 대출·현금화 광고처럼 사기와 스팸 경계에
        # 있는 문장은 두 갈래에 확률이 나뉘어 사기 확률만 보면 놓침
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
        """학습 때와 같은 꼴로 바꿈 (3갈래 모델은 규칙과 같은 정리: 기호 빼기·띄어 쓴 글자 붙이기)"""
        if not self.normalize:
            return masked_text
        from app.detection.context import rule_view

        return rule_view(masked_text)

    def analyze(self, masked_text: str) -> Analysis:
        """주고받은 대화와 128토큰을 넘는 글은 나눠 보고 가장 높은 확률을 씀 (나누는 방법은 windows)
        같은 글을 한 요청에서 여러 번 물어도(사기·스팸 확률, 비슷한 문장) 모델은 한 번만 돔"""
        if (hit := self._cache.get(masked_text)) is not None:
            self._cache.move_to_end(masked_text)
            return hit
        # 줄을 나눈 뒤에 글을 정리함. 먼저 정리하면 "어 왜?"가 "어왜?"로 붙어 대답 줄을 못 알아봄
        probs, vectors = self._run([self.model_text(w) for w in self.windows(masked_text)])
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
        return len(self.windows(text)) > 1

    def windows(self, text: str) -> list[str]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) <= 1:
            return [text]
        sizes = [len(e.ids) for e in self.tokenizer.encode_batch(lines, add_special_tokens=False)]
        # 주고받은 대화는 짧아도 나눠 봄. 통째로 보면 정상 말끼리 섞여 사기처럼 보임
        # 여러 줄 문자 한 통은 통째로 봐야 잡히므로 대답 줄이 있을 때만 나눔
        if any(is_reply(line) for line in lines[1:-1]):
            lines, sizes = self._join_pieces(lines, sizes)
        elif sum(sizes) + len(lines) <= MAX_LEN - 2:  # [CLS]·[SEP]
            return [text]
        # "네", "ㅋㅋ"처럼 아주 짧은 줄과 같은 줄은 한 번만·건너뛰고, 요구가 오는 뒤쪽부터 MAX_WINDOWS줄까지
        picked: list[str] = []
        for line, n in zip(reversed(lines), reversed(sizes), strict=True):
            if n >= MIN_LINE_TOKENS and line not in picked:
                picked.append(line)
                if len(picked) == MAX_WINDOWS:
                    break
        return picked[::-1] or [text]

    @staticmethod
    def _join_pieces(lines: list[str], sizes: list[int]) -> tuple[list[str], list[int]]:
        """대답 줄을 빼고 이웃한 짧은 줄끼리 이음 ("엄마 나 폰 고장났어" / "응?" / "80만원만 보내줘")
        긴 줄은 그 자체로 한 말이라 잇지 않음 (이으면 정상 오탐이 크게 늘어남)"""
        out: list[str] = []
        total: list[int] = []
        joinable = False  # 바로 앞 구간이 조각이라 더 이을 수 있는지
        for line, n in zip(lines, sizes, strict=True):
            if is_reply(line):
                continue
            piece = n <= CHAT_PIECE_TOKENS
            if piece and joinable and total[-1] + n <= CHAT_JOIN_TOKENS:
                out[-1] += " " + line
                total[-1] += n
            else:
                out.append(line)
                total.append(n)
            joinable = piece
        return out, total

    def _run(self, texts: list[str]) -> tuple[np.ndarray, np.ndarray | None]:
        """하나씩 계산함. int8 동적 양자화는 묶음 전체로 범위를 잡아, 묶으면 같은 글도 확률이 크게 달라짐
        (0.72 → 0.96). 돌려주는 것: 갈래별 확률 [글 수, 갈래 수], 정규화한 문장 벡터 [글 수, 차원] 또는 None"""
        outs = []
        for e in self.tokenizer.encode_batch(texts):
            feed = {
                "input_ids": np.array([e.ids], dtype=np.int64),
                "attention_mask": np.array([e.attention_mask], dtype=np.int64),
                "token_type_ids": np.array([e.type_ids], dtype=np.int64),
            }
            outs.append(self.session.run(self.outputs, {k: v for k, v in feed.items() if k in self.inputs}))
        out = [np.concatenate(o) for o in zip(*outs, strict=True)]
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
    """모델 파일이 없거나 읽지 못하면 None (분류 단계를 건너뜀)"""
    if not (MODEL_DIR / "model.onnx").exists():
        log.info("사기 분류 모델 없음: %s", MODEL_DIR)
        return None
    try:
        clf = ScamClassifier()
        clf.analyze("서버를 켠 뒤 첫 검사가 느리지 않게 미리 한 번 돌립니다")
        return clf
    except Exception as e:  # 모델 파일이 깨졌어도 서버는 떠야 함
        log.warning("사기 분류 모델을 읽지 못함: %s", type(e).__name__)
        return None
