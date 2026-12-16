# 평가와 부하 테스트

## 평가셋

- 위치: `backend/eval/` (직접 쓴 합성 메시지, 실제 피해 문자 아님)
- 규모: 202개 파일, 3,924건 (사기 1,711, 정상 2,213)
- 판정 기준: "주의"(40점) 이상을 사기로 봄
- 구성
  - `messages.tsv`: 규칙 조정용 (줄 해시로 dev 80% / test 20%)
  - `holdout*.tsv`: 규칙을 고치기 전에 한 번 재는 블라인드 묶음 (수법별, 같은 낱말을 쓰는 정상 메시지 포함)
  - `everyday.tsv`, `adversarial_suffix.tsv`: 일상 대화 오탐, 끝에 당부를 붙인 사기
  - `llm/`: 규칙이 못 잡는 문장으로 LLM 효과를 재는 묶음
  - `urls/`, `real_sites.txt`: 사칭 도메인과 실제 사이트 목록

## 결과 (규칙만, 2026-12-17)

| 범위 | 재현율 | 오탐률 |
| --- | --- | --- |
| 전체 3,924건 | 83.9% | 0% |
| `messages.tsv` 204건 | 98.7% | 0% |

- 블라인드(처음 보는 수법)는 묶음마다 0~100%로 편차가 큼. 놓친 사기는 대부분 LLM 판단으로 넘어감
- LLM(Gemini) 켰을 때: `messages.tsv` 재현율 100%·오탐 0, `llm/unseen.tsv` 61건 재현율 96.8%(규칙만 38.7%)·오탐 0
- 회귀 테스트: `tests/test_eval_set.py`가 파일마다 오탐 0건과 재현율 하한을 고정

## 실제 데이터로 본 확인

- URL 오탐: 자주 쓰는 사이트 172곳(`eval/real_sites.txt`)에 경고가 뜨지 않음을 서버·확장 테스트가 매번 확인
- 사칭 도메인: 가짜 25개 중 22개(88%) 탐지, 진짜 30개 경고 0개
- 실제 판매 글: 중고나라 156건 중 151건, 당근 90건 모두 "낮음". 원문은 저장소에 넣지 않음
- 기사에 실린 실제 사기 문자 20건: 낯선 링크와 함께면 86.7% 탐지. 원문은 저장소에 넣지 않음

## 자주 나온 놓침 원인

- 처음 보는 수법의 미끼 낱말 없음 (통관, 공모주, 납치 협박 등)
- 한국어 활용형 빈틈 ("어렵"과 "어려", "돼"와 "되")
- 일상 문장까지 잡는 너무 넓은 규칙 → 규칙마다 일상 문장 테스트를 함께 둠

## LLM 호출 비율

- 목표: 전체 검사의 20% 이하
- 이미 "주의" 이상이고 확실한 근거(위험 링크·신고 번호·고위험 문구)가 있으면 묻지 않음
- 정상 중고거래·가족 대화에서 묻는 비율은 `tests/test_eval_set.py`가 20% 이하로 고정

## 명령

```powershell
cd backend; uv run python -m app.jobs.evaluate --show all                  # 규칙만
cd backend; uv run python -m app.jobs.evaluate --file eval/*.tsv           # 파일마다 한 줄
cd backend; uv run python -m app.jobs.evaluate --llm --file eval/llm/unseen.tsv --show all   # LLM 포함 (키 필요)
cd backend; uv run python -m app.jobs.evaluate --cases --llm               # 유사 사례 + LLM (DB·키 필요)
```

## 부하 테스트

- 도구: `app.jobs.loadtest` (동시 사용자 N명, 텍스트·URL 검사 섞음)
- 목표: 동시 100명, URL p95 1초 이하, 텍스트 p95 3초 이하, 하루 5,000건
- 조건: 운영 이미지, CPU 4개, 워커 1개, 규칙·DB 경로 (LLM 끔)

```powershell
cd backend; uv run python -m app.jobs.loadtest --users 100 --requests 20 --think 1
```

| 조건 | 처리량 | p50 | p95 |
| --- | --- | --- | --- |
| 100명, 평균 1초 쉬며 20건 | 75건/초 | 5ms | 10~12ms |
| 100명, 쉬지 않고 10건 (최악) | 167건/초 | 300~365ms | 1.7초 |
| 유사 사례 검색 켬, 텍스트만 | 약 2건/초 (한계) | 430~830ms | 1.1~5.4초 |

- 하루 5,000건(초당 0.06건)은 워커 1개로 충분
- 워커를 늘리려면 요청량 제한을 Redis·DB로 옮겨야 함 (지금은 워커마다 메모리에 따로 있음)
- 메모리 1GB 서버 측정값은 [배포 안내](deploy.md) 참고
