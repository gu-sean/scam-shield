# 사기 문장 분류 모델

- 바탕: `beomi/KcELECTRA-base` (MIT), 학습: `ml/train_classifier.py --export`
- 학습 문장 8234개 (사기 1821): eval/·ml/train_extra.tsv의 합성 문장과 songys/Chatbot_data(MIT) 일상 대화 4000개, 번호는 가린 뒤
- label smoothing 0.0, 무게 True, 최대 128토큰, int8 양자화 ONNX(7비트 가중치)
- 출력: logits[정상, 사기]
- model.onnx는 GitHub 파일 크기 한도(100MB)를 넘어 저장소에 넣지 않음. `deploy/upload.ps1`이 서버로 복사함
- 다시 만들기: `python ml/train_classifier.py --export` (CPU 약 3시간). 바탕 모델 라이선스는 Hugging Face에서 확인
