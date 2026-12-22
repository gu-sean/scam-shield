"""공개 데이터를 ml/data/에 내려받는다 (저장소에는 넣지 않음, .gitignore).

    python ml/fetch_data.py

- songys/Chatbot_data (MIT): 일상 대화. 분류 모델 학습에 정상 문장으로 쓴다.
- meal-bbang/Korean_message (라이선스 표기 없음): 평가 전용. 학습에 넣지 말 것.
"""

import urllib.request
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
FILES = {
    "chatbot/ChatbotData.csv": "https://raw.githubusercontent.com/songys/Chatbot_data/master/ChatbotData.csv",
    "korean_message/lgaidataset.csv": "https://huggingface.co/datasets/meal-bbang/Korean_message/resolve/main/lgaidataset.csv",
}

if __name__ == "__main__":
    for rel, url in FILES.items():
        path = DATA / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            print("있음:", path)
            continue
        urllib.request.urlretrieve(url, path)
        print("받음:", path, path.stat().st_size, "bytes")
