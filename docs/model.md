# 자체 분류 모델

규칙과 LLM이 가르지 못한 글을 서버 안에서 한 번 더 보는 모델. 외부로 보내지 않음.

## 지금 모델

- 바탕: `beomi/KcELECTRA-base` (MIT), 정상·사기 2갈래, int8 ONNX 약 110MB
- 만든 방법: 그전 모델과, 띄어쓰기가 어긋난 사본 2,500개를 더해 학습한 모델의 가중치를 50%·50%로 평균 (`ml/average_models.py`)
- 코드: `backend/app/ai/classifier.py`, 파일: `backend/app/models/scam_clf/` (`model.onnx`는 저장소에 없음. 없으면 규칙만으로 판정)
- 역할: LLM 판정이 없을 때 점수를 올리기만 함 (+30). 0점 글은 '주의'까지, 확실한 문구로 이미 '주의'인 글은 '높음'
- 끄기: `.env`에 `SCAM_CLASSIFIER=false`. 0점 글만 빼려면 `SCAM_CLASSIFIER_WIDE=false`

| 글 | 문턱 |
| --- | --- |
| 규칙이 애매하다고 본 것 | 0.85 |
| 규칙이 0점인 것 | 0.9 |
| 나눠 본 것 | 0.95 |

글을 넣는 방법

- 한 문장, 문자 한 통: 통째로
- 주고받은 대화: "네", "ㅋㅋ" 같은 대답 줄을 빼고, 짧은 말은 잇고 긴 말은 따로
- 128토큰이 넘는 글: 줄마다, 뒤쪽 10구간까지
- 기호·띄어쓰기로 비튼 글: 규칙과 같은 방식으로 되돌린 뒤 (`config.json`의 `normalize`)

## 성능

규칙 + 모델의 최종 판정('주의' 이상), LLM 없음.

**공개 데이터** (만드는 데 쓰지 않은 test. 실제에 가장 가까운 값)

| 묶음 | 잡은 비율 |
| --- | --- |
| 사기 (돈·정보·사칭 낱말이 있는 393건) | 89.6% |
| 스팸 (그 밖의 도박·성인 광고 등 3,480건) | 76.5% |
| 정상 오탐 (4,333건) | 0.4% |

**직접 쓴 문장** (학습 문장과 쓴 사람이 같아 실제보다 후함)

| 묶음 (건수) | 재현율 | 오탐 |
| --- | --- | --- |
| 새 문장 1 (133) | 100% | 0.0% |
| 새 문장 2 (75) | 96.8% | 0.0% |
| 새 문장 3 (85, 문자 알림 꼴·오타) | 97.1% | 2.0% |
| 새 문장 4 (85, 대출·결제·배송 알림) | 100% | 2.2% |
| 새 문장 5 (60, 정상 안내와 같은 꼴의 사기) | 100% | 5.0% |
| 우회 문장 (133, 비튼 글자) | 98.3% | 0.0% |
| 합성 대화 (416) | 98.9% | 4.7% |
| 변형: 전각 (438) | 98.9% | 1.6% |
| 변형: 붙여 씀 (438) | 95.1% | 2.8% |
| 변형: 군데군데 띄움 (438) | 98.4% | 4.7% |
| 변형: 글자마다 띄움 (438) | 95.1% | 2.8% |
| 변형: 글자마다 점 (438) | 98.9% | 3.6% |

- 사기·스팸은 낱말로 가른 근사치
- 변형: 새 문장 1~5의 글자를 비튼 것 (`backend/ml/variants.py`). 군데군데 띄움은 학습 사본과 만드는 방식이 같아 실제보다 후함
- 약점: 할부·창업자금·환전 구인처럼 돈 낱말이 든 정상 광고, 띄어쓰기가 어긋난 정상 글 (줄었지만 아직 반듯한 글보다 오탐이 많음)

## 학습 자료

| 자료 | 쓰임 |
| --- | --- |
| `backend/eval/` 합성 문장, `backend/ml/train_extra.tsv` 보강 문장 | 학습 |
| songys/Chatbot_data (MIT) 일상 대화 4,000개 | 학습 (정상) |
| 위 문장을 이은 대화 조각 600개 | 학습 |
| 위 문장의 띄어쓰기를 어긋나게 한 사본 2,500개 (사기 비율은 원래대로 25%) | 학습 |
| `backend/eval/reported.tsv` 승인된 신고 | 반은 학습, 반은 평가 |
| `backend/ml/fresh_test*.tsv` | **평가 전용** |
| meal-bbang/Korean_message (라이선스 표기 없음) | **평가 전용**. dev는 약점 찾기, test는 마지막 측정에만 |

- 공개 데이터는 `python ml/fetch_data.py`로 `ml/data/`에 받음 (저장소에 넣지 않음)
- 쓰지 않는 것: jmjmjm3/kor-smishing-message (비상업 라이선스), MalwareBazaar (학습 금지)

## 다시 학습하고 바꾸기

`backend` 폴더에서 실행. 학습 도구(torch·transformers)는 개발 PC에만 둠.

1. 학습 (CPU 약 1시간 반~4시간, 남은 메모리 3GB·디스크 3GB 필요). 50묶음마다 저장하므로 꺼지면 같은 명령으로 이어서 함

   ```powershell
   python ml/train_classifier.py --export --spacing 2500 --out ml/data/cand_new
   ```

2. 지금 모델과 평균 (새 모델만 쓰면 정상 문장까지 사기로 확신하기 쉬움). 두 모델의 `_fp32.onnx` 원본 필요

   ```powershell
   python ml/average_models.py ml/data/cand_next_fp32.onnx ml/data/cand_new_fp32.onnx --out ml/data/cand_next2
   ```

3. 관문: 묶음마다 재현율이 2%p 넘게 줄거나 오탐이 0.5%p 넘게 늘면 실패. 걸리면 `--old-weight 0.6`처럼 비중을 바꿔 다시

   ```powershell
   uv run python ml/gate.py --candidate ml/data/cand_next2
   ```

4. 통과하면 지금 모델을 `ml/data/`에 복사해 두고, 새 파일을 `app/models/scam_clf/`에 넣음. `ml/fetch_model.py`의 `SHA256`은 Hugging Face에 새 파일을 올릴 때 함께 바꿈
5. 배포: `deploy/upload.ps1`이 VM 안에서 확률이 같은지 먼저 확인 ([배포 안내](deploy.md))

- 되돌리기: 복사해 둔 폴더를 다시 넣고 배포

## 모델 파일 받기·올리기 (Hugging Face)

`model.onnx`(약 110MB)는 GitHub 파일 한도(100MB)를 넘어 Hugging Face에 둠. `backend` 폴더에서 실행.

- 받기: `uv run python ml/fetch_model.py` (다른 파일이면 쓰지 않음)
- 올리기 (모델을 바꿨을 때)

   ```powershell
   uv run hf auth login    # 처음 한 번, 본인 계정으로
   uv run hf upload gusean/scam-shield-kcelectra app/models/scam_clf . --exclude README.md
   uv run hf upload gusean/scam-shield-kcelectra ml/model_card.md README.md
   ```

- 모델 소개 글: `ml/model_card.md`

## 주의할 점

- 양자화는 `reduce_range=True, per_channel=True` 유지. 빼면 AVX2만 있는 운영 VM에서 확률이 틀어짐
- 여러 구간을 한 번에 묶어 계산하지 않음. 함께 묶인 글에 따라 확률이 달라짐
- 번호 가리기가 `ㅋ`를 다른 자모 코드로 바꿈. 자모 정규식은 되돌린 뒤 비교 (`is_reply`)

## 해 봤지만 쓰지 않은 것

| 시도 | 까닭 |
| --- | --- |
| 띄어쓰기가 어긋난 글을 붙여서 한 번 더 보기 | 오탐은 조금만 줄고 사기를 더 놓침 |
| 스팸을 셋째 갈래로 (`--spam`) | 정상 홍보 문자와 모임 회비 이야기까지 스팸으로 봄 |
| 잡담을 앞에 붙인 대화 1,500개 추가 | 되풀이한 문장을 외워 정상 문장도 확신함 |
| 새로 학습한 모델만 쓰기 | 비튼 정상 문장 오탐이 세 배로 늚 |
| 대화를 모두 줄마다 보기 | 대답 사이에 쪼개진 사기를 놓침 |
| 스팸 확률을 위험에서 빼기 | 불법 대출·소액결제 현금화 광고를 놓침 |
