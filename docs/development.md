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
cd backend; uv run ruff check .; uv run pytest
cd extension; npm run lint; npm run compile; npm test
cd extension; $env:VITE_E2E="1"; npm run build; npm run e2e   # API를 localhost:8000에 띄운 뒤
```

- e2e: 빌드한 확장을 실제 크롬에 올려 경고·팝업·우클릭·중고거래·사진·녹음·파일·기록·접근성 확인
  - API는 `RATE_LIMIT_PER_MINUTE=200 RATE_LIMIT_IP_PER_MINUTE=1000`으로 띄움 (기본 한도로는 도중에 막힘)
  - 끝나면 `VITE_E2E` 없이 다시 빌드 (시험용 장터 주소가 든 빌드라 배포하면 안 됨)
- CI: `.github/workflows/ci.yml`이 푸시·PR마다 서버, 확장, e2e를 돌림. 외부 키는 쓰지 않음

| 환경 변수 | 뜻 |
| --- | --- |
| `CHROME` | 브라우저 경로 (Edge도 가능) |
| `API_BASE` | 다른 API 서버 |
| `E2E_RULES_ONLY=1` | 자체 AI 모델 없이 띄운 서버로 시험 (CI) |
| `E2E_SHOTS=1` | 화면 사진을 `extension/e2e-*.png`로 저장 |
| `E2E_SPEECH=<모델 폴더>;<녹음.wav>` | 받아쓰기까지 확인. 빌드할 때 `VITE_MODEL_HOST=http://127.0.0.1:8769/`도 필요 |

## 폴더 구조

```text
backend/app/
  main.py          API 경로
  checks/          검사 한 건의 판정: text(글), url(주소), files(파일), model(자체 모델), advice(안내 문구)
  detection/       규칙: rules/(문구 규칙표), combos(조합), context(조심하라는 글 가리기), domain(주소), masking(번호 가리기)
  lookups/         외부 조회: 세이프 브라우징, 도메인 생성일, 인증서, 악성 파일
  stores/          DB: 위험 목록, 신고, 번호 집계
  ai/              자체 분류 모델, LLM, 임베딩
  cases/  jobs/    실제 사례 수집, 주기 작업과 운영자 도구
backend/eval/      평가 문장 (holdout/: 규칙을 고치기 전에 재는 묶음)
backend/ml/        모델 학습과 관문
extension/
  entrypoints/     화면과 백그라운드
  components/      화면 부품
  lib/             site/(사이트·링크·판매 글), text/(문구·가리기·AI), media/(사진·녹음·파일), view/(페이지 위 창)
  scripts/e2e/     실제 크롬 시험 (e2e.mjs가 순서대로 돌림)
```

- 문구 규칙은 `detection/rules/`에서 가장 가까운 주제 파일에 더함. 파일 순서가 화면에 보이는 이유의 순서임
- 확장 코드 검사는 Biome(`extension/biome.json`). 줄 정리는 끄고 오류만 봄

## API

| 경로 | 하는 일 |
| --- | --- |
| `GET /health` | 상태 확인 |
| `GET /v1/brands` | 보호 브랜드 목록 |
| `GET /v1/blocklist/prefixes` | 위험 호스트 해시 앞부분 (10분 캐시) |
| `POST /v1/check/url` · `text` · `file` | 주소·글·파일 특징 검사 |
| `POST /v1/feedback` | 판정이 틀렸다는 신고 |
| `POST /v1/report/identifier` | 번호·계좌 신고 |

- 명세: [openapi.json](openapi.json). API를 바꾸면 `uv run python -m app.jobs.export_openapi`
- 개인정보처리방침 페이지: `GET /privacy`. `docs/privacy.md`를 고치면 `uv run python -m app.jobs.export_privacy`
- 요청량 제한과 결과 캐시는 메모리에 둠 (서버 1대 기준)

## 검사 흐름

1. **사이트**: 확장 안 규칙과 위험 호스트 해시 목록으로 먼저 봄. 걸린 것만 `/v1/check/url`에 묻고, '주의' 이상이면 경고
2. **글**: 번호를 가린 뒤 `/v1/check/text`. 2,000자가 넘으면 세 조각까지 나눠 가장 위험한 결과를 보임
3. **링크**: 들어가지 않고 주소만 확인. 단축 주소는 "어디로 가는지 알 수 없습니다"
4. **중고거래**: 게시글의 "이 거래 검사"를 누를 때만 글을 읽음
5. **사진·녹음·파일**: 브라우저 안에서 읽고, 글이나 특징 코드만 보냄

### 사이트 규칙

- 보호 브랜드 38곳의 유사 도메인, 브랜드 이름 끼워 넣기·쪼개기, 다른 나라 글자(`xn--`), 한글 브랜드 도메인
- IP 주소, `@` 앞에 진짜 주소, 값싼 도메인에 붙인 과태료·부고·결제 이름
- 안내하는 공식 주소: 그 브랜드의 공식 도메인 중 흉내 낸 이름과 가장 가까운 것

**가짜 로그인 화면 찾기** (`extension/lib/site/page.ts`, 기본 꺼짐): 주소가 멀쩡한 해킹된 사이트용

| 신호 | 점수 | 뜻 |
| --- | --- | --- |
| `PAGE_BRAND_MISMATCH` | +40 | 비밀번호 칸이 있고 제목이 "브랜드 + 로그인"뿐인데 공식 도메인이 아님 |
| `PAGE_COPIES_BRAND` | +40 | 비밀번호 칸이 있고 링크·그림·폼의 절반 이상이 한 브랜드의 공식 사이트로 감 |
| `ASKS_ALL_SECRETS` | +40 | 보안카드 번호표를 20칸 이상 물음 |
| `FORM_POSTS_ELSEWHERE` · `BRAND_IN_PATH` | +20 | 위 신호가 있을 때만 보탬 |

- 한계: 로고 그림만 있는 화면, iframe 안이나 6초 뒤에 뜨는 비밀번호 칸은 놓침

### 중고거래 게시글

| 사이트 | 게시글 주소 | 읽는 곳 |
| --- | --- | --- |
| 중고나라 | `/product/<번호>` | 상품 정보(schema.org Product JSON-LD) |
| 당근 | `/kr/buy-sell/<제목-글ID>/` | 같음 |
| 번개장터 | `/products/<번호>` | 본문(`main`) 글자 중 추천 상품 앞까지 |

- 화면 구조(클래스 이름)에 기대지 않음. 사이트가 바뀌면 `extension/lib/site/listing.ts`의 `LISTING_SITES`, `TAIL_MARKERS`를 고침
- 근거가 AI 모델 하나뿐이면 경고 대신 "확인이 필요합니다" (`forListing`)

## 글 판정

`backend/app/checks/text.py`의 `check_text`. 40점 이상 '주의', 70점 이상 '위험도 높음'.

1. **문구 규칙** (`detection/rules/`): 문구당 +10(최대 +30), 같은 유형 3개 이상 +20
   - 비튼 글자("송.금", "카/톡", 전각·보이지 않는 문자)는 되돌려 읽음
   - 진짜 알림과 문구가 같은 사기는 일반 전화번호·비공식 링크 같은 조건이 함께 있을 때만 셈
2. **조합 점수**

   | 신호 | 점수 | 내용 |
   | --- | --- | --- |
   | `HIGH_RISK_PHRASE` | +30 | 안전계좌, 현금 전달, 대출 선상환, 상품권 핀번호, 원격 앱 등 (규칙 276개 중 199개) |
   | `SCRIPT_COMBO` | +30 | 가족·상사·기관·판매자라는 주장 + 송금·인증번호·앱 요구 |
   | `LURE_LINK` | +30 | 택배·과태료·부고 같은 미끼 문구 + 공식이 아닌 링크 |
   | `HIDDEN_ADDRESS` | +40 | "ⓐkko②.com"처럼 글자를 바꿔 적은 주소 |
   | `SPLIT_WORDS` | +30 | "택*배", "대.출". 다른 의심 문구가 있을 때만 |
   | `CALLBACK_LURE` | +10 | "해외결제 승인 … 본인 아니면 고객센터로" |
   | `WARNING_CONTEXT` | −10 | "조심해", "사기래"처럼 사기를 경고하는 말 |

3. **링크·신고 번호**: 글 속 링크를 사이트 검사와 같은 방식으로 봄. 공식 도메인은 미끼로 보지 않음. 누구나 만드는 단축 주소(20곳)는 공식으로 치지 않음
4. **LLM** (`llm.py`, 선택): 의심 신호가 있지만 70점 미만인 글만 물음 → '사기' +30, '정상' −20
   - 위험 링크·신고 번호·고위험 문구가 있으면 '정상'으로 깎지 않음 (본문에 심은 지시 방어)
   - 서버 키가 없으면 질문(`llm_request`)을 확장에 돌려주고, 확장이 사용자 키로 물어 답(`llm_verdict`)을 붙여 다시 요청
5. **자체 모델** (`classifier.py`): LLM 판정이 없을 때 점수를 올리기만 함. [모델 안내](model.md)

- 요약·안내: 수법(협박·기관 사칭·투자·대출·부업 등)에 맞춤 (`situation()`)
- `unchecked`: 돈·정보·앱 요구나 낯선 링크가 있는데 AI 판정을 받지 못한 글. "확인이 필요합니다"로 보임
- 말만 거는 첫 단계("번호 잘못 보냈어요")는 위험도를 올리지 않고 다음에 볼 점만 안내

## 화면

| 파일 | 내용 |
| --- | --- |
| [assets/theme.css](../extension/assets/theme.css) | 색·모서리·그림자 값 (밝은·어두운 화면) |
| [assets/ui.css](../extension/assets/ui.css) | 버튼·스위치·결과 카드 등 공통 모양 |
| [assets/page.css](../extension/assets/page.css) | 탭으로 여는 화면의 배치 |
| [components/ui.tsx](../extension/components/ui.tsx) | 결과 카드·스위치·아이콘 |
| [lib/view/ui.ts](../extension/lib/view/ui.ts) | 페이지 위 창 (Shadow DOM, 같은 CSS) |
| [lib/text/copy.ts](../extension/lib/text/copy.ts) | 화면 문구 |
| [lib/text/help.ts](../extension/lib/text/help.ts) | "이미 돈이나 정보를 보냈어요"의 상황 5가지와 근거. 절차가 바뀌면 여기만 고침 |

**결과**

- 순서: 판정 → 검사한 글 → 할 일 → 이유(접어 둠) → 신고·주의 문구
- 색: 높음 빨강, 주의 노랑, 의심할 점 없음 옅은 남색, 판단하지 못함·오류 회색. 초록은 공식 사이트에만. 글자와 방패 모양으로도 구별
- 점수는 '주의' 이상에서 이유를 펼쳤을 때만 표시 (0점은 안전 보장으로 읽힘). 검사하지 않은 것을 안전하다고 쓰지 않음
- 할 일은 행동("돈을 보내지 마세요")을 굵게 먼저, 까닭은 아래에 가늘게 (`lib/text/copy.ts` splitAction). 서버 문구는 한 줄에 행동 하나가 들어가게 씀
- 쉬운 말: 도메인 → 주소, IP 주소 → 숫자로 된 주소, 확장자 → 파일 종류. 꼭 필요한 용어는 "바꾼 값(해시)"처럼 괄호에 넣음
- 결과 문장은 `glue`로 그려 괄호와 조사, "이 글"·"볼 수 있습니다"가 줄 사이에서 끊기지 않게 함 (복사하는 글에는 쓰지 않음)
- "결과 복사"에 검사한 글은 넣지 않음
- 기다리는 동안에는 결과가 나올 때까지 하지 말 일을 먼저 보여 주고, 실패하면 까닭과 "다시 검사" 버튼을 둠

**사이트 경고**

- '주의'는 오른쪽 위 창, '높음'은 화면을 가리고 초점을 창 안에 둠. 닫아도 방패 아이콘에 `!`가 남음
- 서버 답이 2.5초 넘게 걸리면 로컬 규칙만으로 '주의'를 먼저 띄움
- 페이지가 경고를 지우거나 덮으면 다시 띄움 (사용자가 닫기 전까지)
- 주소는 사이트의 진짜 이름만 강조 (`naver.com.login-check.top` → **login-check.top**)

**팝업과 기록**

- 첫 화면은 지금 사이트의 상태부터. 결과가 있으면 결과를 먼저 보여 주고 사이트 상태는 한 줄로 둠
- 우클릭 검사 중 탭을 닫거나 창을 띄울 수 없는 곳이면 팝업에서 결과를 이어 보임
- 쓰던 글과 마지막 결과는 10분 동안 메모리에 남음 (`lib/kept.ts`)
- 기록은 최근 50건. 하나씩 또는 모두 지울 수 있고, 팝업을 닫기 전까지 되돌릴 수 있음 (`lib/history.ts`)

**공통 기준**

- 대비: 글자 4.5:1, 조작부 테두리·초점 3:1 이상
- 어두운 화면, 큰 글씨, 움직임 줄이기, 고대비, 400% 확대, 키보드 조작 지원
- 서버 문자열과 페이지 글은 `textContent`로만 넣음. 아이콘은 [lib/view/icons.ts](../extension/lib/view/icons.ts)의 고정 SVG만 씀

## 파일 검사

- 확장(`lib/media/file.ts`): 형식·이름·압축 목록·APK 권한·웹 문서와 PDF의 수상한 점을 코드로 바꿈. 서버로는 SHA-256, 형식, 코드만 보냄
- 서버(`app/checks/files.py`): 코드의 뜻과 안내. 메시지로 받은 APK는 그것만으로 '주의', 위험 권한마다 +20
- 해시 조회(`app/lookups/malware_bazaar.py`): 비영리만 무료, 대량 조회와 모델 학습 사용 금지

| 종류 | 읽는 것 |
| --- | --- |
| ZIP·7z·TAR·RAR·ALZ·ISO·CAB·LZH | 파일 목록 |
| EGG | 못 읽음 (`ARCHIVE_UNSEEN`으로 알림) |
| 파일 2,000개(ZIP은 5만 개) 초과, TAR 64MB 뒤쪽 | 앞부분만. 다른 신호가 없으면 `ARCHIVE_UNSEEN`으로 알림. 7z는 끝까지 읽음 |
| APK | `AndroidManifest.xml`의 권한. 못 읽으면 `APK_UNREADABLE` |
| 300MB 초과 | 해시 없이 특징만 |

- 한계: 실제 악성 파일로 탐지율을 재지 않음. RAR·ALZ는 형식 설명대로 만든 시험 파일로만 확인

## 사진 검사

- `lib/media/image.ts`: QR(`lib/media/qr.ts`가 하나씩 떼어 `jsqr`로) → 줄 쌓기(`lib/media/ocr-flat.ts`) → 글자(`tesseract.js`, 한국어+영어)
- QR: 여러 개면 모두 읽어 사진 위와 결과에 같은 번호를 붙임. 느린 PC에서 빠뜨리지 않게 시간으로 끊지 않음 (24백만 화소 잔무늬 사진에서 약 3초)
- 줄 쌓기: 색 말풍선을 흰 바탕 검은 글자로 바꾸고 한 줄씩 쌓음 (섞인 색에서 한쪽 글을 빠뜨리지 않게)
- `lib/media/ocr-text.ts`: 폭에서 꺾인 주소·낱말·번호를 이음. 번호가 꺾인 채면 가려지지 않으므로 고칠 때 주의
- 누운 사진은 네 방향으로 읽어 바로 세움. 글자가 없는 사진은 엔진을 부르지 않음
- 시간 제한: 처음 읽기 60초(글줄이 안 보이면 30초), 더 읽기 15초
- 잔무늬로 보이면 가장 빽빽한 400px 조각만 먼저 읽고, 글이 아니면 거기서 끝냄 (빽빽한 문서도 잔무늬로 보이므로 읽어 봐야 갈림)
- 송금 확인 캡처는 진위를 가리지 않고 "은행 앱에서 직접 확인" 안내
- 엔진·학습 파일(약 8.5MB, Apache-2.0)은 빌드할 때 `ocr/`로 복사. 스토어에 올릴 때 라이선스 고지 필요

| 측정 (메신저 화면처럼 그린 사진 160장) | 결과 |
| --- | --- |
| 원문과 같은 판정 | 160/160 |
| 사기 경고 | 80/80 |
| 정상 오탐 | 1/80 (원문도 오탐) |

- 한계: 그린 그림으로만 측정. 실제 캡처, 비스듬한 사진, 손글씨는 재지 않음

## 녹음 검사 (실험)

- `lib/media/speech.ts`(화면) → `speech-worker.ts`(transformers.js, CPU) → `speech-text.ts`(나누기, 불러 준 번호를 숫자로)
- 앞 5분만. 조용한 곳에서 28초씩 자르고, 도중에 그만둔 조각은 나눠 다시 들음
- 모델: `onnx-community/whisper-base` 8비트(약 77MB, Apache-2.0). 누를 때 한 번 받고 판을 고정
- 실행 엔진(약 14MB)은 확장에 들어 있음. 여러 CPU를 쓰려고 확장 화면을 격리함 (`cross_origin_*`)

| 측정 (합성 음성) | 글자 일치 | 사기 경고 | 정상 오탐 |
| --- | --- | --- | --- |
| 문장 48개 | 90.2% | 21/24 | 1/24 |
| 같은 문장, 전화 음질 | 84.6% | 20/24 | 1/24 |
| 새로 쓴 통화 20건 | 94.1% | 10/10 | 0/10 |
| 같은 통화, 다른 목소리 + 전화 음질 | 88.5% | 8/10 | 0/10 |

- 속도: 25초 녹음에 13~29초
- 한계: 실제 통화(말 겹침, 사투리, 잡음)는 더 낮을 것. 누가 한 말인지 나누지 않음. amr은 못 읽음

## LLM 고르기

- 기본은 **사용자 키**: 확장 설정 화면에서 연결, 호출은 `extension/lib/text/llm.ts`
- 서버 키는 선택. 순서는 `LLM_…` → `LLM2_…` → Groq → Gemini. OpenAI 호환 API면 어디든 가능

```
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
LLM_API_KEY=...
LLM_MODEL=gemini-3.5-flash-lite
```

- 바꾸기 전에 평가: `uv run python -m app.jobs.evaluate --llm --file eval/llm/unseen.tsv --show all`
- 글이 가는 회사가 바뀌면 [개인정보처리방침](privacy.md)도 고침

## 데이터

| 출처 | 내용 | 조건 |
| --- | --- | --- |
| URLhaus (abuse.ch) | 악성코드 유포 URL | 무료 키, 5분보다 자주 받지 않기 |
| Google Safe Browsing v4 | 피싱·악성코드 (요청 시 조회) | 비상업용, 경고에 출처 표기, 캐시 기간 준수 |
| RDAP | 도메인 생성일. 30일 안 되면 `NEW_DOMAIN` +20 | 키 없음 |
| crt.sh | 생성일을 모를 때 인증서 첫 발급일. 30일 안 되면 `NEW_CERT` +20 | 키 없음, 느리고 자주 실패 |
| [정책브리핑](https://www.korea.kr) | 사기 경보 보도자료 | 공공누리 제1유형(출처표시) |
| [찾기 쉬운 생활법령](https://www.easylaw.go.kr) | 중고거래·전자금융범죄 | 영리 포함 자유 이용 |

- 공유 호스트(`docs.google.com`, `github.com`)와 공식 도메인은 URL이 정확히 같을 때만 막음
- 생성일·인증서는 모두 합쳐 최대 2초만 기다리고, 늦은 답은 다음 검사에 반영
- 인터넷이 없을 때: `DOMAIN_AGE_LOOKUP=false`
- 위험 URL 동기화: `uv run python -m app.jobs.sync_feeds`
- 사례 수집: `uv run python -m app.jobs.collect_cases --pages 3` (bge-m3 약 2.3GB를 처음 한 번 받음)
- 비슷한 사례는 '주의' 이상에서 2건까지 보여 주고 점수에는 넣지 않음

## 사용자 신고와 집계

| 종류 | 저장하는 것 | 반영 |
| --- | --- | --- |
| 판정 신고 | 가린 본문 앞 200자, 입력·설치 ID 해시 | 운영자 검토 뒤 |
| 번호·계좌 신고 | 번호·설치 ID·IP 대역 해시 | 설치 3곳·네트워크 3곳 이상 또는 운영자 확인: +40 |
| 위험한 글 속 번호 집계 (`sightings.py`) | 서버 비밀값으로 만든 HMAC, 7일 | 설치·네트워크 3곳 이상: +20 (혼자서는 '주의'가 안 됨) |

- 응답에 신고 수를 담지 않음 (번호 떠보기 방지)
- 보관: 검토 끝난 신고 90일, 검토 전 180일, 번호 신고 365일
- `HASH_SECRET`이 바뀌면 집계가 새로 시작됨

## 운영자 도구

`cd backend; uv run python -m app.jobs.admin <명령>`

| 명령 | 하는 일 |
| --- | --- |
| `stats` | 통계 |
| `feedback list [--status pending]` | 검토 대기 신고 보기 |
| `feedback accept ID [--label 유형]` / `reject ID` | 승인·반려. 승인한 글은 `eval/reported.tsv`에 추가 |
| `identifier verify 번호 --kind phone` / `unverify` | 운영자 확인 번호로 표시 |
| `blocklist add URL` / `remove URL` | 수동 블랙리스트 |

## 규칙을 바꿀 때

- 주소 규칙·마스킹·호스트 해시는 확장(`extension/lib/`)과 서버(`backend/app/`)를 함께 고침
- 평가셋 오탐 0건·재현율 하한: `uv run pytest tests/test_eval_set.py`
- 같은 낱말의 일상 문장을 `tests/test_scam_rules.py`에 추가
- 정규식 반복은 `\d{1,4}`, `.{0,20}`처럼 길이를 묶음
- 한국어 활용형("어려"/"어렵", "돼"/"되")을 모두 넣음
- 새 홀드아웃은 규칙을 고치기 전에 먼저 잼 ([평가](evaluation.md))

## 넣지 않은 것과 까닭

| 후보 | 까닭 |
| --- | --- |
| 화면 해시(pHash) 비교 | 창 크기만 달라도 못 알아봄. 모든 사이트를 찍는 권한 필요 |
| 사진·녹음을 LLM에 직접 묻기 | 가리지 않은 사진과 목소리가 밖으로 나감 |
| 서버에서 받아쓰기 | 녹음이 밖으로 나가고 서버 메모리가 모자람 |
| whisper-small (241MB) | 글자 일치 95.5%지만 두 배 느리고 세 배 큼 |
| VirusTotal | 무료 키는 서비스용으로 쓸 수 없음 |
| OpenPhish · PhishTank | 탐지 서비스 사용 금지 · 가입 막힘 |
