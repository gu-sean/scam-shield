# 평가와 부하 테스트

## 평가셋

- 위치: `backend/eval/` (직접 쓴 합성 메시지, 실제 피해 문자 아님)
- 규모: 3,924건 (사기 1,711, 정상 2,213)
- 판정 기준: '주의'(40점) 이상을 사기로 봄

| 파일 | 쓰임 |
| --- | --- |
| `messages.tsv` | 규칙 조정용 (줄 해시로 dev 80% / test 20%) |
| `holdout*.tsv` | 규칙을 고치기 전에 먼저 재는 묶음 (수법별, 같은 낱말의 정상 메시지 포함) |
| `everyday.tsv`, `adversarial_suffix.tsv` | 일상 대화 오탐, 끝에 당부를 붙인 사기 |
| `llm/` | 규칙이 못 잡는 문장 (LLM 효과 측정) |
| `urls/`, `real_sites.txt` | 사칭 도메인, 실제 사이트 |

## 결과

| 범위 | 재현율 | 오탐률 |
| --- | --- | --- |
| 규칙만, 전체 3,924건 | 83.8% | 0% |
| 규칙만, `messages.tsv` 204건 | 98.7% | 0% |
| 규칙 + LLM(Gemini), `messages.tsv` | 100% | 0% |
| 규칙 + LLM(Gemini), `llm/unseen.tsv` 61건 (규칙만 38.7%) | 96.8% | 0% |

- 규칙을 이 문장들로 다듬어 실제보다 후한 값. 실제에 가까운 값은 [모델 안내](model.md)의 공개 데이터 표
- `tests/test_eval_set.py`가 파일마다 오탐 0건과 재현율 하한을 고정

## 실제 자료로 본 확인

- 자주 쓰는 사이트 172곳: 헛경고 0
- 사칭 도메인 25개 중 22개(88%) 탐지, 진짜 30개 헛경고 0
- 실제 판매 글: 중고나라 156건 중 151건, 당근 90건 모두 '낮음'
- 기사에 실린 실제 사기 문자 20건: 낯선 링크와 함께면 86.7% 탐지
- 판매 글과 기사 원문은 저장소에 넣지 않음

## 놓치는 까닭

- 처음 보는 수법이라 미끼 낱말이 없음
- 한국어 활용형 빈틈 ("어렵"과 "어려", "돼"와 "되")
- 작은 가게의 진짜 안내와 문구가 같음 ("988,000원 결제완료 문의 02-…")

## LLM 호출 비율

- 목표: 정상 거래·가족 대화의 20% 이하 (`tests/test_eval_set.py`가 고정)
- 이미 '주의' 이상이고 확실한 근거(위험 링크·신고 번호·고위험 문구)가 있으면 묻지 않음

## 명령

`backend` 폴더에서 실행.

```powershell
uv run python -m app.jobs.evaluate --show all                                   # 규칙만
uv run python -m app.jobs.evaluate --file eval/*.tsv                            # 파일마다 한 줄
uv run python -m app.jobs.evaluate --llm --file eval/llm/unseen.tsv --show all  # LLM 포함 (키 필요)
uv run python -m app.jobs.evaluate --cases --llm                                # 유사 사례 + LLM (DB·키 필요)
```

## 부하 테스트

- 목표: 동시 100명, URL p95 1초 이하, 글 p95 3초 이하, 하루 5,000건
- 조건: 운영 이미지, CPU 4개, 워커 1개, 규칙·DB 경로 (LLM 끔)

```powershell
uv run python -m app.jobs.loadtest --users 100 --requests 20 --think 1
```

| 조건 | 처리량 | p50 | p95 |
| --- | --- | --- | --- |
| 100명, 평균 1초 쉬며 20건 | 75건/초 | 5ms | 10~12ms |
| 100명, 쉬지 않고 10건 (최악) | 167건/초 | 300~365ms | 1.7초 |
| 유사 사례 검색 켬, 글만 | 약 2건/초 (한계) | 430~830ms | 1.1~5.4초 |

- 하루 5,000건은 워커 1개로 충분. 워커를 늘리려면 요청량 제한을 Redis·DB로 옮겨야 함
- 메모리 1GB 서버 측정값: [배포 안내](deploy.md)
