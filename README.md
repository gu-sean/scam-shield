<div align="center">

<img src="docs/images/logo.png" alt="Scam Shield 로고" width="300">

# Scam Shield: 사기 탐지 Chrome 확장

**의심스러운 사이트와 메시지, 열어 보기 전에 확인하세요.**

</div>

- 의심스러운 사이트에 들어가면 바로 경고
- 받은 문자·채팅·사진·녹음·파일을 검사해 위험도와 할 일을 안내
- 전화번호·계좌번호는 확장 안에서 가린 뒤 분석

<p align="center">
  <img src="docs/images/screens.png" alt="사이트 경고창, 메시지 검사 결과, 지금 사이트, 검사 기록 화면" width="820">
</p>

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| **사이트 자동 경고** | 진짜를 흉내 낸 주소(`naevr.com`)와 알려진 피싱·악성 주소를 경고하고 공식 사이트로 안내. 위험도가 높으면 화면을 가림 |
| **가짜 로그인 화면 찾기** (선택) | 주소는 멀쩡한데 안에 가짜 로그인 화면을 심은 사이트를 찾음. 설정에서 켤 때만 |
| **메시지 검사** | 팝업에 붙여넣거나, 글을 드래그해 우클릭 → "사기인지 검사" |
| **링크 검사** | 링크 우클릭 → "링크 검사". 들어가지 않고 실제로 갈 주소와 위험도를 보여 줌 |
| **중고거래 검사** | 번개장터·중고나라·당근 게시글의 "이 거래 검사" 버튼 |
| **사진 검사** | 문자·채팅 캡처(5장까지)를 브라우저 안에서 읽음. 사진 속 QR 코드는 여러 개라도 모두 검사하고 번호로 표시 |
| **녹음 검사** (실험) | 통화 녹음을 브라우저 안에서 받아써 검사. 처음 한 번 약 77MB를 내려받음 |
| **파일 검사** | 앱 설치 파일(.apk)·압축 파일·문서의 꾸민 이름, 위험한 권한, 알려진 악성 파일 여부 |
| **보기 편한 화면** | 큰 글씨, 어두운 화면, 키보드 조작 지원. 판단 이유는 쉬운 말로 |
| **피해 대처 안내** | 송금, 중고거래, 개인정보, 앱 설치, 협박 상황별로 지금 할 일과 신고처 |
| **검사 기록** | 최근 50건을 내 브라우저에만 보관. 하나씩 또는 모두 지우기 |
| **신고** | 틀린 판정, 놓친 사이트, 사기에 쓰인 번호·계좌 (번호는 해시로만 전송) |

## 판단 방법

<p align="center">
  <img src="docs/images/architecture.png" alt="브라우저 안에서 읽고 번호를 가린 뒤, 서버가 규칙과 자체 AI 모델로 판단하는 흐름" width="820">
</p>

1. **확장 안 규칙**: 보호 브랜드 38곳의 유사 도메인, 과태료·부고를 흉내 낸 주소 등. 걸리지 않으면 서버에 묻지 않음
2. **서버 규칙과 위험 목록**: 사기 문구, URLhaus, Google 세이프 브라우징, 도메인 생성일로 점수를 매김
3. **자체 AI 모델**: 애매한 글을 서버 안의 한국어 모델(KcELECTRA)이 한 번 더 봄
4. **AI 문맥 판단** (선택): 자기 AI 키(Gemini·Groq)를 연결하면 애매한 글의 문맥을 물음

## 성능

직접 만들지 않은 공개 문자 데이터로 측정 (규칙 + 자체 AI 모델).

| 항목 | 결과 |
| --- | --- |
| 사기 문자를 잡은 비율 | 89.6% (393건) |
| 도박·성인 광고를 잡은 비율 | 77.0% (3,480건) |
| 정상 문자를 잘못 경고한 비율 | 0.4% (4,333건) |
| 자주 쓰는 사이트 172곳의 헛경고 | 0곳 |

- 사진·녹음은 만든 자료로만 측정. 실제 캡처와 통화에서는 더 낮을 수 있음
- 자동 판단이라 틀리거나 놓칠 수 있음. 송금·정보 입력 전에는 공식 경로로 한 번 더 확인
- 자세한 수치: [모델 안내](docs/model.md) · [평가](docs/evaluation.md)

## 개인정보

- **방문 기록**: 보내지 않음. 확장 안 규칙에 걸린 사이트의 주소만 서버에 물음
- **글**: 검사를 누른 글만, 번호·이메일을 가린 뒤 보냄. 원문은 저장하지 않음
- **사진·녹음·파일**: 브라우저 안에서만 읽음. 보내는 것은 읽은 글과, 파일의 해시·형식·수상한 점 이름뿐
- **위험한 글 속 번호**: 암호화한 값으로 7일 동안만 셈
- 전문: [개인정보처리방침](docs/privacy.md)

## 설치

```powershell
cd extension
npm install
npm run build
```

- `chrome://extensions` → **개발자 모드** 켜기 → **압축해제된 확장 프로그램을 로드합니다** → `extension/.output/chrome-mv3` 선택
- 서버 주소: `extension/.env.production`

## 개발

```powershell
docker compose up -d db                                    # 로컬 DB (선택)
cd backend; uv sync; uv run uvicorn app.main:app --reload  # API: http://localhost:8000/docs
cd extension; npm install; npm run dev                     # 확장 개발 모드
```

- 테스트: 서버 `uv run pytest`, 확장 `npm run lint`·`npm test`, 실제 Chrome `npm run e2e`
- 자체 AI 모델 파일(약 110MB)은 저장소에 없음. 없으면 규칙만으로 판정하므로 위 성능보다 낮음 ([받는 방법](docs/model.md#모델-파일-받기올리기-hugging-face))
- 폴더 구조와 규칙: [개발 안내](docs/development.md)

| 영역 | 사용 기술 |
| --- | --- |
| 확장 | WXT, React 19, TypeScript, Vitest, Biome, tesseract.js, transformers.js |
| 서버 | FastAPI, psycopg, onnxruntime, uv, pytest, ruff |
| 데이터 | PostgreSQL 17 + pgvector |
| 외부 연동 | URLhaus, MalwareBazaar, Google Safe Browsing, RDAP, crt.sh |
| 운영 | Oracle Cloud 무료 VM, Docker Compose, Caddy |

## 라이선스

- 코드: [MIT](LICENSE)
- 확장에 함께 담은 라이브러리: [licenses.txt](extension/public/licenses.txt)
