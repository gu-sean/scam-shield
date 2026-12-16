<div align="center">

<img src="docs/images/logo.png" alt="Scam Shield 로고" width="300">

# Scam Shield: 사기 탐지 Chrome 확장

**의심스러운 사이트와 메시지, 열어 보기 전에 확인하세요.**

의심스러운 사이트에 들어가면 바로 경고하고, 받은 문자나 채팅을 붙여 넣으면 사기 수법과 비교해 위험도와 대처 방법을 알려 줍니다. 전화번호·계좌번호는 확장 안에서 가린 뒤 분석합니다.

</div>

## 주요 기능

| 기능 | 설명 |
| --- | --- |
| **사이트 자동 경고** | 진짜 사이트를 흉내 낸 주소(`naevr.com`, 다른 나라 글자로 흉내 낸 `kаkаobank.com` 등), 알려진 피싱·악성 주소에 들어가면 화면 오른쪽 위에 경고. 공식 사이트로 바로 이동 |
| **메시지 검사** | 문자·카톡 내용을 팝업에 붙여 넣거나, 웹페이지 글을 드래그해 우클릭 → "사기 의심 검사" |
| **중고거래 검사** | 번개장터·중고나라·당근 게시글에 "이 거래 검사" 버튼. 외부 메신저 유도, 택배 거래 고집, 가짜 안전결제 링크 등을 찾음 |
| **대처 안내** | 위험도(높음·주의·특이사항 없음)와 점수, 발견한 신호, 지금 해야 할 일(예: 기존 번호로 직접 전화, 112·은행 지급정지) |
| **비슷한 실제 사례** | 정책브리핑·생활법령의 실제 사기 사례 중 비슷한 것을 함께 보여 줌 |
| **신고** | 판정이 틀렸을 때, 메시지 속 번호·계좌가 사기에 쓰였을 때 신고 (번호는 해시로만 전송) |

## 어떻게 판단하나요

1. **확장 안 규칙**: 주소 모양(유사 도메인, 보호 브랜드 31곳, IP 주소, `@` 속임수)을 먼저 봅니다. 걸리지 않는 사이트는 서버에 묻지 않습니다.
2. **서버 규칙과 위험 목록**: 사기 문구 규칙, 위험 URL 목록(URLhaus·사용자 신고), Google 세이프 브라우징, 도메인 생성일로 점수를 매깁니다.
3. **AI 문맥 판단**: 규칙만으로 애매한 경우에만 LLM에 문맥을 물어 보완합니다.

자동 판단이라 틀리거나 놓칠 수 있습니다. 돈을 보내거나 정보를 입력하기 전에는 공식 경로로 한 번 더 확인하세요.

## 개인정보

- **방문 기록을 보내지 않습니다.** 확장 안 규칙에 걸린 사이트의 주소만 서버에 묻습니다. 자동 검사를 끄면 주소를 전혀 보내지 않습니다.
- **검사를 누른 글만 보냅니다.** 전화번호·계좌번호·카드번호·주민등록번호·이메일은 가린 뒤 보내고, 원문은 저장하지 않습니다.
- **검사 기록은 내 브라우저에만** 남습니다 (최근 50건).

## 설치

```powershell
cd extension
npm install
npm run build
```

`chrome://extensions` → 오른쪽 위 **개발자 모드** 켜기 → **압축해제된 확장 프로그램을 로드합니다** → `extension/.output/chrome-mv3` 폴더 선택.
운영 서버 주소는 `extension/.env.production`에 있습니다.

## 구성

| 영역 | 사용 기술 |
| --- | --- |
| 확장 | WXT, React 19, TypeScript, Vitest |
| 서버 | FastAPI, psycopg, uv, pytest, ruff |
| 데이터 | PostgreSQL 17 + pgvector, bge-m3 임베딩 |
| 외부 연동 | URLhaus, Google Safe Browsing, RDAP, Gemini(OpenAI 호환 LLM 교체 가능) |
| 운영 | Oracle Cloud 무료 VM, Docker Compose, Caddy(Let's Encrypt) |

## 개발

```powershell
docker compose up -d db                                    # 로컬 DB (선택)
cd backend; uv sync; uv run uvicorn app.main:app --reload  # API: http://localhost:8000/docs
cd extension; npm install; npm run dev                     # 확장 개발 모드
```

테스트: 서버 `uv run pytest`, 확장 `npm test`, 실제 Chrome 통합 시험 `npm run e2e`.
