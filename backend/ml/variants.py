"""글자를 비튼 변형. 관문(ml/gate.py)과 학습 보강(ml/train_classifier.py --spacing)이 함께 씀

같은 글은 늘 같은 꼴로 바뀜 (씨앗을 글에서 만듦). 사기와 정상에 똑같이 적용해 오탐이 느는지도 봄
"""

import random
import re

_BETWEEN = re.compile(r"(?<=[가-힣])(?=[가-힣])")
_GAP = re.compile(r"(?<=[가-힣]) +(?=[가-힣])")


def fullwidth(text: str) -> str:
    """영문·숫자·기호를 전각으로 (한글에는 전각이 따로 없음)"""
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in text)


def no_space(text: str) -> str:
    return _GAP.sub("", text)


def loose_space(text: str, rate: float = 0.3, seed: int = 0) -> str:
    """음절 사이를 rate 확률로 띄움 ("입금 확인이" → "입 금 확인 이")"""
    rnd = random.Random(f"{seed}{text}")
    return _BETWEEN.sub(lambda _: " " if rnd.random() < rate else "", text)


def every_space(text: str) -> str:
    return _BETWEEN.sub(" ", text)


def dotted(text: str) -> str:
    return _BETWEEN.sub(".", text)


VARIANTS = {
    "전각": fullwidth,
    "붙여 씀": no_space,
    "군데군데 띄움": loose_space,
    "글자마다 띄움": every_space,
    "글자마다 점": dotted,
}
