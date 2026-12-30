---
language: ko
license: mit
base_model: beomi/KcELECTRA-base
pipeline_tag: text-classification
library_name: onnx
tags:
  - scam-detection
  - phishing
  - smishing
---

# Scam Shield: 한국어 사기 문자 분류 모델

한국어 문자·채팅이 사기인지 가리는 모델. [Scam Shield](https://github.com/gu-sean/scam-shield)의 서버가 규칙으로 가르지 못한 글에 씀.

- 바탕: `beomi/KcELECTRA-base`, 정상·사기 2갈래
- 형식: int8 ONNX (약 110MB), CPU에서 실행
- 출력: `logits` [정상, 사기]

## 성능

모델만이 아니라 **규칙과 모델을 합친 최종 판정**의 값. 만드는 데 쓰지 않은 공개 문자 데이터로 측정.

| 항목 | 결과 |
| --- | --- |
| 사기 문자를 잡은 비율 | 89.6% (393건) |
| 정상 문자를 잘못 경고한 비율 | 0.4% (4,333건) |

## 학습 자료

- 직접 쓴 합성 문장 (실제 피해 문자 아님)
- songys/Chatbot_data (MIT)의 일상 대화

## 쓸 때 주의

- 넣기 전에 전화번호·계좌번호를 가리고 비튼 글자를 되돌려야 함 (저장소의 `mask_text`, `rule_view`)
- 할부·창업자금처럼 돈 낱말이 든 정상 광고를 사기로 보기도 함
- 틀리거나 놓칠 수 있음. 이 결과만으로 사람이나 거래를 판단하지 말 것
