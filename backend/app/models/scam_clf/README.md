# 사기 문장 분류 모델

- `ml/average_models.py`로 `cand_avg_fp32.onnx`과 `cand_local_fp32.onnx`을 60%·40%로 평균, int8 ONNX(7비트 가중치)
- 바탕: `beomi/KcELECTRA-base` (MIT). 학습·평가·교체 방법은 docs/model.md
- model.onnx는 GitHub 파일 크기 한도(100MB)를 넘어 저장소에 넣지 않음. `deploy/upload.ps1`이 서버로 복사함
