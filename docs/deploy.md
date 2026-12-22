# 배포 안내

운영 서버는 Oracle Cloud 무료 VM 한 대입니다. API, DB(Postgres + pgvector), HTTPS(Caddy)를 Docker Compose로 함께 띄우고, 주기 작업과 DB 백업은 VM의 cron이 돌립니다.

## 운영 서버

| 항목 | 값 |
| --- | --- |
| VM | Oracle 오사카 무료 AMD `VM.Standard.E2.1.Micro` (메모리 1GB, 스왑 2GB), Ubuntu 24.04 |
| 주소 | `https://138-2-45-136.sslip.io` (sslip.io: 이름에 적힌 IP를 돌려주는 무료 DNS, Let's Encrypt 인증서는 Caddy가 받음) |
| 설정 | `deploy/.env`에 `API_DOMAIN`, `POSTGRES_PASSWORD`, `SMALL_VM=1` |
| 설치한 것 | `docker.io`, `docker-compose-v2`, `docker-buildx`, iptables 80/443 열고 `netfilter-persistent save` |
| 재부팅 | 컨테이너(`restart: unless-stopped`), 방화벽, 스왑, cron, 데이터가 그대로 살아남 (약 1분) |

- 내 도메인으로 바꿀 때: VM의 `deploy/.env`에서 `API_DOMAIN`만 바꾸고 `sh deploy/jobs.sh up`.
- VM을 새로 만들어야 할 때: `uv run deploy/oci_launch.py`가 무료 모양을 자리가 날 때까지 요청합니다(파일 머리말 참고).

## 메모리 1GB 설정 (`SMALL_VM=1`)

`jobs.sh`가 `deploy/docker-compose.small.yml`을 얹습니다.

- 유사 사례 검색(bge-m3)을 끕니다(`CASE_SEARCH=false`). 판정은 같고, "비슷한 실제 사례"와 LLM 참고 사례만 빠집니다.
- 사례 수집 작업은 건너뜁니다.
- 컨테이너 메모리 상한: DB 256MB, API 400MB, Caddy 64MB. Postgres 설정도 줄입니다.
- 자체 분류 모델(KcELECTRA-base int8, 약 110MB)은 켠 채로 둡니다. 모델을 읽은 API는 약 245MB, VM 남은 메모리 약 420MB (2026-12-18 측정).
- `model.onnx`는 저장소에 없고 `deploy/upload.ps1`이 복사합니다. 모델 파일은 아직 따로 보관하지 않으므로, 개발 PC의 `backend/app/models/scam_clf/`와 `backend/ml/data/`를 잃지 않게 해 둡니다 (다시 만들려면 CPU로 약 3시간).
- 모델이 서버 것과 다르면 `upload.ps1`이 먼저 `deploy/check_model.ps1`로 VM 컨테이너 안 확률을 개발 PC와 비교하고, 다르면 올리지 않습니다.
- 자체 모델은 한 번에 하나만 돌고, 2초 넘게 기다리면 그 요청은 규칙으로만 판정합니다(결과는 캐시하지 않음).
- 상태 점검: `deploy/crontab`의 10분마다 `jobs.sh status` → `deploy/logs/status.log`. API 350MB·VM 남은 메모리 150MB·응답 2초를 넘으면 '경고'가 붙습니다.

로컬에서 잰 값 (위험 URL 약 11.8만 건, 규칙·DB 경로만):

| 상황 | 메모리 최대 | 응답 시간 |
| --- | --- | --- |
| 위험 URL 목록 갱신 중 | 333MB (작업 컨테이너 포함) | - |
| 동시 100명, 쉬지 않고 1,000건 | 191MB, 강제 종료 없음 | p50 2.0초, p95 8.0초 |
| CPU 1개, 100명이 2초씩 쉬며 1,000건 | - | p50 70ms, p95 690ms |

메모리가 넉넉한 ARM VM(12GB)이면 `SMALL_VM=0`으로 두고 사례 검색까지 켭니다(bge-m3를 올리면 약 1.5GB 사용).

## 처음 배포

1. **VM 준비**: Ubuntu VM에 Docker를 설치하고 80·443을 엽니다. DB 포트는 열지 않습니다(compose 안에서만 접속). 1GB VM이면 스왑 2GB를 만듭니다.
2. **키 파일 복사 (처음 한 번)**: `backend/.env`와 `deploy/.env`(`deploy/.env.example` 참고)를 VM에 올립니다. `backend/.env`의 `DATABASE_URL`은 운영 compose가 VM 안 DB 주소로 덮어씁니다.

   ```powershell
   ssh -i $HOME\.ssh\oracle-scam-shield ubuntu@<VM IP> "mkdir -p ~/scam-shield/backend ~/scam-shield/deploy"
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield backend\.env ubuntu@<VM IP>:~/scam-shield/backend/.env
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield deploy\.env ubuntu@<VM IP>:~/scam-shield/deploy/.env
   ```

3. **코드 올리고 실행**: `deploy/upload.ps1`이 서버에 필요한 파일만 묶어(키·가상환경·모델·확장·평가 데이터 제외) VM에 풀고 다시 빌드해 띄웁니다. 띄우기 전에 `db/schema.sql`을 DB에 적용합니다(이미 있는 표와 데이터는 그대로 두고 새 표·열만 더함). 코드를 고칠 때마다 다시 실행합니다. PowerShell에서 실행합니다(Git Bash의 tar로는 묶이지 않음).

   ```powershell
   .\deploy\upload.ps1 -Server ubuntu@<VM IP> -Key $HOME\.ssh\oracle-scam-shield
   ```

4. **데이터 옮기기 (선택)**: 로컬 DB의 위험 URL 목록과 사례를 덤프해 VM에서 복원합니다. 복원은 덮어쓰기 전에 지금 DB를 한 번 백업합니다.

   ```powershell
   docker exec 111-db-1 pg_dump -U scam -d scam_shield -Fc -f /tmp/local.dump; docker cp 111-db-1:/tmp/local.dump local.dump
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield local.dump ubuntu@<VM IP>:~/scam-shield/local.dump
   ```

   VM에서: `sh ~/scam-shield/deploy/jobs.sh restore ~/scam-shield/local.dump && docker compose -f ~/scam-shield/deploy/docker-compose.prod.yml restart api`

5. **주기 작업**: `deploy/crontab`을 VM에 설치합니다(`crontab ~/scam-shield/deploy/crontab`). LF 줄바꿈이어야 합니다(CRLF면 "bad minute"으로 거절).

   | 작업 | 주기 (한국 시각) |
   | --- | --- |
   | 위험 URL 목록 갱신 `sync-feeds` | 매일 03:17 |
   | 사기 사례 수집 `collect-cases` (1GB 설정에서는 건너뜀) | 매주 월 04:40 |
   | DB 백업 `backup` (`deploy/backups/`, 14일 보관) | 매일 02:05 |

   손으로 돌릴 때: `sh deploy/jobs.sh sync-feeds | collect-cases | backup | restore <파일>`. 로그는 `deploy/logs/`에 남습니다.
   백업은 같은 VM 디스크에 있으므로 가끔 내려받아 둡니다: `scp -i <키> "ubuntu@<VM IP>:~/scam-shield/deploy/backups/*.dump" .`

6. **확장 빌드**: 운영 API 주소는 `extension/.env.production`에 있습니다. `npm run build`·`npm run zip`이 이 주소로 빌드하고 `host_permissions`도 이 주소로 바뀝니다. `npm run dev`는 `localhost:8000`을 씁니다.

   ```powershell
   cd extension; npm run zip
   ```

## 보안·제한 설정

- **이미지**: `.dockerignore`로 `.env`, `.venv`, `.models`를 빼고, 루트가 아닌 사용자(uid 10001)로 실행합니다.
- **요청량 제한**: 설치 ID마다 분당 20회·하루 300회, 접속 IP마다 분당 120회·하루 3,000회. 설치 ID는 지어낼 수 있어서 IP 한도를 함께 겁니다. 기록은 메모리에만 있고 하루 넘게 요청이 없던 키는 지웁니다.
- **보안 헤더**: Caddy가 HSTS(1년), `nosniff`, `no-referrer`를 붙이고 `Server` 헤더를 숨깁니다. `jobs.sh up`이 Caddy를 다시 띄워 바뀐 `Caddyfile`을 읽힙니다.
- **접속 IP**: Caddy가 클라이언트가 보낸 `X-Forwarded-For`를 버리고 실제 접속 IP로 채워 넘깁니다.
- **본문 크기**: 64KB까지. Caddy(`request_body max_size`)와 API(`max_body_size`) 두 곳에서 막아 413을 돌려줍니다.
- **API 문서**: 운영은 `ENV=production`이라 `/docs`, `/openapi.json`이 닫혀 있습니다. 명세는 [openapi.json](openapi.json)으로 내보내 둡니다. API를 바꾸면 `uv run python -m app.jobs.export_openapi`로 다시 만들고, 어긋나면 테스트가 실패합니다.

개인정보처리방침: [privacy.md](privacy.md)
