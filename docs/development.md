# 개발 안내

## 로컬 실행

- 필요: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 20 이상, Docker

```powershell
docker compose up -d db                                    # DB (없어도 API는 뜸)
cd backend; uv sync; uv run uvicorn app.main:app --reload  # http://localhost:8000/docs
cd extension; npm install; npm run dev                     # 확장이 설치된 크롬 창
```

- 키: `backend/.env.example`을 `backend/.env`로 복사해 채움 (비우면 그 연동을 건너뜀)
- 직접 설치: `npm run build` → `chrome://extensions` → 개발자 모드 → `extension/.output/chrome-mv3`

## 테스트

```powershell
cd backend; uv run pytest; uv run ruff check .
cd extension; npm run compile; npm test
cd extension; $env:VITE_E2E="1"; npm run build; npm run e2e   # API를 localhost:8000에 띄운 뒤
```

- e2e: 빌드한 확장을 크롬에 올려 설치 안내, 가짜 도메인 경고, "이 거래 검사", 팝업 검사, 검사 기록을 확인
  - 크롬 137부터 `--load-extension`이 막혀 개발자 도구 프로토콜(`Extensions.loadUnpacked`)로 올림
  - `CHROME`: 브라우저 경로 (Edge도 가능), `API_BASE`: 다른 서버, `E2E_SHOTS=1`: 화면 사진을 `extension/e2e-*.png`로 저장
  - `VITE_E2E=1`: 시험용 장터 주소(`listing.localhost`)를 게시글로 인식. 배포 빌드에는 들어가지 않음
- CI: `.github/workflows/ci.yml`이 푸시·PR마다 백엔드(pgvector DB 포함), 확장 빌드, e2e를 돌림. 외부 키는 쓰지 않음

## 구현 범위

| 영역 | 내용 |
| --- | --- |
| 확장 | 자동 검사 경고창, 우클릭·팝업 검사, 중고거래 "이 거래 검사", 신고 버튼, 믿는 사이트, 큰 글씨, 검사 기록 50건(브라우저에만), 설치 안내, 키보드·화면 읽기 지원 |
| API | `/health`, `/v1/brands`, `/v1/check/url`, `/v1/check/text`, `/v1/blocklist/prefixes`(10분 캐시), `/v1/feedback`, `/v1/report/identifier` |
| 판정 | URL 규칙, 개인정보 가림, 문구 규칙, 위험 URL 목록, Safe Browsing, 도메인 생성일, LLM, 유사 사례 검색 |
| 운영 | 요청량 제한·결과 캐시(메모리, 서버 1대 기준), 운영자 도구, VM cron 주기 작업 |

## 화면 디자인

- 색·모서리: [lib/theme.ts](../extension/lib/theme.ts) 한 곳에서 팝업·설치 안내·페이지 위 창(Shadow DOM)이 함께 씀
- 어두운 화면: 브라우저 설정(prefers-color-scheme)을 따름
- 색 대비: 위험도 글자색은 밝은·어두운 바탕 모두 4.5:1 이상. 띠·막대는 더 밝은 `-accent` 색
- 아이콘: [lib/icons.ts](../extension/lib/icons.ts)의 고정 SVG (서버 문자열을 넣지 않음)
- 팝업: 입력(맨 위, Ctrl+Enter) → 결과(위험도 → 점수 막대 → 신호 → 번호 붙은 할 일) → 기록 → 설정 스위치
- 페이지 위 창: 맨 위에 "Scam Shield"와 닫기, 안전한 선택만 큰 버튼, "이 사이트 믿기"·"경고가 틀렸어요"는 작은 링크, 움직임 줄이기 설정 존중

## 동작 흐름

1. **사이트 검사 (확장 안)**: 주소를 로컬 규칙과 위험 호스트 해시 목록(SHA-256 앞 8자리)으로 봄. 걸리지 않으면 서버에 묻지 않음
   - 규칙: 보호 브랜드 31곳의 유사 도메인, 브랜드명 끼워 넣기, IP 주소, IP처럼 꾸민 도메인, `@` 앞에 진짜 주소, 다른 나라 글자(`xn--`), 한글 브랜드 도메인
2. **서버 확인**: 신호가 있으면 `/v1/check/url` 점수를 받아 "주의" 이상이면 경고창
3. **텍스트 검사**: 우클릭·팝업 → 번호를 가린 뒤 `/v1/check/text`. 2,000자가 넘으면 최근 말이 있는 끝부분 2,000자를 줄 단위로 검사
4. **중고거래**: 번개장터·중고나라·당근 게시글에 "이 거래 검사" 버튼. 누를 때만 게시글을 읽음

| 사이트 | 게시글 주소 | 읽는 곳 |
| --- | --- | --- |
| 중고나라 | `/product/<번호>` | 상품 정보(schema.org Product JSON-LD) |
| 당근 | `/kr/buy-sell/<제목-글ID>/` | 같음 (가격이 `"9000.0"` 꼴) |
| 번개장터 | `/products/<번호>` | 본문(`main`) 글자에서 "이 상품과 비슷해요"·"상점정보" 앞까지 |

- 화면 구조(클래스 이름)에 기대지 않음. 사이트가 바뀌면 `extension/lib/listing.ts`의 `LISTING_SITES`, `TAIL_MARKERS`를 고침
- 당근은 화면을 다시 그리며 버튼을 지우므로, 사라지면 다시 붙임 (사용자가 숨긴 경우 제외)

## 텍스트 판정

`backend/app/pipeline.py`의 `check_text`. 40점 이상 "주의", 70점 이상 "위험".

1. **문구 규칙** (`detection/text_rules.py`): 의심 문구당 +10(최대 +30), 같은 유형 3개 이상 +20
   - 글자를 비튼 메시지("송.금", "카/톡", "ㅅㅓㄴ입금", 전각·보이지 않는 문자)는 규칙용 사본에서만 붙여 읽음
2. **대본 점수**: 정상 대화에 거의 없는 조합

| 신호 | 점수 | 내용 |
| --- | --- | --- |
| 고위험 문구 `HIGH_RISK_PHRASE` | +30 | 안전계좌, 현금 전달, 비밀 요구, 대출 선상환·작업비, 가짜 안전결제 링크, 상품권 핀번호, 원격 앱, 코인 복구 문구 등 (규칙 239개 중 168개) |
| 주장 + 요구 `SCRIPT_COMBO` | +30 | 가족·상사·기관·대출·판매자라는 주장 + 송금·인증번호·앱·선입금 요구 |
| 미끼 문구 + 링크 `LURE_LINK` | +30 | 택배·과태료·미납·보상금·부고 문구 + 공식이 아닌 링크 |
| 결제 알림 + 전화 유도 `CALLBACK_LURE` | +10 | "해외결제 승인 … 본인 아니면 고객센터로" |
| 경고 문맥 `WARNING_CONTEXT` | −10 | "조심해", "사기래"처럼 사기를 경고하는 말 (이때 대본 점수 없음) |

3. **URL·신고 번호**: 메시지 속 링크를 URL 검사와 같은 방식으로 봄
   - 점을 바꿔 쓴 주소(`[.]`, `[dot]`, `。`, "점 com")도 링크로 읽음
   - 공식 도메인 링크는 미끼로 보지 않음. 단 누구나 만드는 단축 주소(20곳)는 공식으로 치지 않음
   - 이동 링크(`link.naver.com/bridge?url=…`)는 안의 주소를 따로 봄
4. **LLM** (`llm.py`): 의심 신호가 있지만 70점 미만인 메시지만 물음 → "사기" +30, "정상" −20
   - 위험 링크·신고 번호·고위험 문구가 있으면 "정상"으로 깎지 않음 (본문에 심은 지시 방어)
   - 키가 없거나 실패하면 점수는 그대로 두고 "다른 경로로 확인하라"고 안내
   - 규칙이 놓친 사기가 모두 LLM에 가는지는 테스트가 평가셋 전체로 확인

**행동 안내**: "낮음"은 기본 안내, "주의" 이상은 유형(사칭·중고거래·피싱)별 안내. 수법이 분명하면(규칙 코드·본문 낱말) 그 수법의 안내로 바꿈. 목록은 `pipeline.py` 참고.

## LLM 고르기

- 순서: `LLM_…` → `LLM2_…` → Groq → Gemini, 설정한 것만 씀
- OpenAI 호환 API(`/chat/completions`)면 주소·키·모델만 넣으면 됨. 키를 비우면 내 컴퓨터 모델(Ollama 등)도 가능
- 응답은 JSON 스키마 강제 → 안 되면 JSON 모드 → 그래도 틀리면 "판단 보류"
- 지금 설정: Gemini OpenAI 호환 주소

```
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=...
LLM_MODEL=gemini-3.5-flash-lite
```

- 바꾸면 쓰기 전에 평가: `uv run python -m app.jobs.evaluate --llm --file eval/llm/unseen.tsv --show all`
- 메시지가 가는 회사가 바뀌면 [개인정보처리방침](privacy.md)도 고침

## 데이터

**위험 URL 목록**

| 출처 | 내용 | 조건 |
| --- | --- | --- |
| URLhaus (abuse.ch) | 악성코드 유포 URL | 무료 Auth-Key, 5분보다 자주 받지 않기 |
| Google Safe Browsing v4 | 피싱·악성코드 (요청 시 조회) | 비상업용, 경고에 출처 표기, 캐시 기간 준수 |
| 수동 등록·사용자 신고 | `source='manual'` / `'user_report'` | 30일 정리 대상에서 빠짐 |

- 공유 호스트(`docs.google.com`, `github.com` 등)와 공식 도메인은 URL이 정확히 같을 때만 막음
- 동기화: `uv run python -m app.jobs.sync_feeds` (키 없이 시험: `--file tests/fixtures/urlhaus_recent.csv`)
- 쓰지 않는 것: OpenPhish(탐지 서비스 사용 금지), PhishTank(가입 막힘)

**사기 사례 (RAG)**

| 출처 | 내용 | 이용 조건 |
| --- | --- | --- |
| [정책브리핑](https://www.korea.kr) | 사기 경보 보도자료 | 공공누리 제1유형(출처표시) |
| [찾기 쉬운 생활법령](https://www.easylaw.go.kr) | 중고거래·전자금융범죄 | 영리 포함 자유 이용 |

- 텍스트만 쓰고, 결과에 출처와 원문 링크를 표시
- "주의" 이상이고 유사도 0.53 이상, 같은 수법·유형의 사례 2건까지 보여 줌
- 점수에는 넣지 않음: 유사도가 정상·사기를 가르지 못함 (주제만 비슷해도 높게 나옴)
- 임베딩: bge-m3(1024차원) + fastembed(CPU), 처음 실행 때 약 2.3GB를 `backend/.models`에 받음
- 수집: `uv run python -m app.jobs.collect_cases --pages 3` (`--dry-run`: 저장 없이 확인)

**도메인 생성일 (RDAP)**

- 만든 지 30일 안 된 도메인 `NEW_DOMAIN` +20. 키 없음 (.kr은 KISA RDAP)
- 메시지 속 링크는 3개까지, 공식 도메인·IP는 조회 안 함. 하루 캐시, 4초 안에 안 되면 모르는 것으로 둠
- 인터넷이 없을 때: `.env`에 `DOMAIN_AGE_LOOKUP=false`

## 사용자 신고

| API | 보내는 것 | 저장하는 것 |
| --- | --- | --- |
| `POST /v1/feedback` | 판정이 틀렸다는 신고 | 가린 본문 앞 200자, 입력 해시, 설치 ID 해시 (검토 대기) |
| `POST /v1/report/identifier` | 번호·계좌의 해시 | 설치 ID 해시마다 한 표, IP 대역 해시 (IP 원문 저장 안 함) |

- 서로 다른 설치 3곳·네트워크 3곳 이상이 신고했거나 운영자가 확인한 번호만 반영 (`REPORTED_IDENTIFIER` +40)
- 응답에 신고 수를 담지 않음 (번호 떠보기 방지). 같은 신고는 다시 저장하지 않음
- 보관: 검토 끝난 신고 90일, 검토 전 180일, 번호 신고 365일 (`sync_feeds`가 매일 정리)
- 한계: 전화번호 해시는 되돌릴 수 있어 DB 접근을 최소로 둠

## 운영자 도구

```powershell
cd backend; uv run python -m app.jobs.admin stats
```

| 명령 | 하는 일 |
| --- | --- |
| `feedback list [--status pending]` | 검토 대기 신고 보기 |
| `feedback accept ID [--label 유형]` / `reject ID` | 승인·반려. 승인한 텍스트는 `eval/reported.tsv`에 추가 |
| `identifier verify 번호 --kind phone` / `unverify` | 운영자 확인 번호로 표시 |
| `blocklist add URL` / `remove URL` | 수동 블랙리스트 |

## 규칙을 바꿀 때

- URL 규칙·마스킹·호스트 해시는 확장(`extension/lib/`)과 서버(`backend/app/`)에 두 벌. 한쪽을 고치면 다른 쪽과 양쪽 테스트도 고침
- 텍스트 규칙을 고치면 확인할 것
  - 평가셋 오탐 0건·재현율 하한: `uv run pytest tests/test_eval_set.py`
  - 같은 낱말의 일상 문장이 "낮음"인지: `tests/test_scam_rules.py`에 일상 문장 추가
  - 긴 반복 입력 속도: 정규식 반복은 `\d{1,4}`, `.{0,20}`처럼 길이를 묶음
  - 한국어 활용형: "어려"/"어렵", "돼"/"되"를 모두 넣음
- 새 홀드아웃은 규칙을 고치기 전에 한 번 재서 [평가 문서](evaluation.md)에 남김
