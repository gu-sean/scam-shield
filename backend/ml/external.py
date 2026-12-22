"""내려받은 공개 데이터 읽기 (ml/fetch_data.py로 ml/data/에 받음, 저장소에는 넣지 않음).

- 정상 대화: songys/Chatbot_data (MIT). 학습에 정상 문장으로 쓴다.
- 평가 전용: meal-bbang/Korean_message (라이선스 표기 없음 → 학습에 쓰지 않고 성능 측정에만 쓴다).
  class 1 = 일상 글(정치 댓글 등), 2 = 피싱·스팸(가족 사칭·스미싱·도박·성인 광고), 3 = 택배·배송 안내(정상으로 본다).

과적합을 막으려고 평가 데이터는 '근접 중복 묶음' 단위로 dev/test 반씩 나눈다. 숫자·기호·띄어쓰기를 지운 뼈대가
앞 40자까지 같으면 같은 묶음이다 (같은 틀에 이름·번호만 바꾼 문자가 양쪽에 나뉘면 점수가 부풀려진다).
dev는 모델·설정을 고르는 데만, test는 마지막 보고에만 쓴다.
"""

import csv
import hashlib
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
CHATBOT = DATA / "chatbot" / "ChatbotData.csv"
KOREAN_MESSAGE = DATA / "korean_message" / "lgaidataset.csv"

_NOT_LETTER = re.compile(r"[^가-힣a-zA-Z]")


# Korean_message의 '피싱·스팸'(class 2)을 돈·정보·사칭 낱말로 가른다 (근사치).
# 걸리면 사기 쪽, 아니면 도박·성인 광고 등 스팸
FRAUD_WORDS = re.compile(
    r"엄마|아빠|이모|누나|아들|딸|계좌|입금|송금|이체|인증|비밀번호|비번|결제|대출|환급|택배|배송|카드|은행|본인|상품권"
    r"|설치|검찰|경찰|금감원|수사|명의|보험"
)


def fraud_like(text: str) -> bool:
    return bool(FRAUD_WORDS.search(text))


def skeleton(text: str) -> str:
    return _NOT_LETTER.sub("", text).lower()


def cluster_key(text: str) -> str:
    return skeleton(text)[:40]


def split_of(text: str) -> str:
    h = hashlib.sha1(cluster_key(text).encode("utf-8")).digest()[0]
    return "dev" if h % 2 == 0 else "test"


def chatbot_normals() -> list[str]:
    """일상 대화 문장 (질문과 답 모두). 너무 짧은 말(4자 미만)은 뺀다."""
    out: list[str] = []
    seen: set[str] = set()
    with CHATBOT.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            for t in (row["Q"], row["A"]):
                t = t.strip()
                if len(t) >= 4 and t not in seen:
                    seen.add(t)
                    out.append(t)
    return out


def korean_message(split: str | None = None) -> list[tuple[int, str, str]]:
    """(라벨 0/1, 종류, 본문). split이 dev·test면 그 반쪽만."""
    names = {"1": "일상 글", "2": "피싱·스팸", "3": "택배 안내"}
    out: list[tuple[int, str, str]] = []
    seen: set[str] = set()
    with KOREAN_MESSAGE.open(encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            t = (row.get("content") or "").strip()
            c = (row.get("class") or "").strip()
            if not t or c not in names or t in seen:
                continue
            seen.add(t)
            if split and split_of(t) != split:
                continue
            out.append((1 if c == "2" else 0, names[c], t[:2000]))
    return out
