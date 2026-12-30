# 배포 안내

- Oracle Cloud 무료 VM 한 대에 API, DB(Postgres + pgvector), HTTPS(Caddy)를 Docker Compose로 띄움
- 주기 작업과 백업은 VM의 cron이 돌림

## 운영 서버

| 항목 | 값 |
| --- | --- |
| VM | Oracle 오사카 무료 AMD `VM.Standard.E2.1.Micro` (메모리 1GB, 스왑 2GB), Ubuntu 24.04 |
| 주소 | `https://138-2-45-136.sslip.io` (sslip.io: 이름에 적힌 IP를 돌려주는 무료 DNS). 인증서는 Caddy가 받음 |
| 설정 | `deploy/.env`에 `API_DOMAIN`, `POSTGRES_PASSWORD`, `SMALL_VM=1` |
| 설치한 것 | `docker.io`, `docker-compose-v2`, `docker-buildx`, iptables 80/443 열고 `netfilter-persistent save` |
| 배포 중 요청 | Caddy가 API가 다시 뜰 때까지 최대 25초 붙잡아 둠. `Caddyfile`은 바뀌었을 때만, 검사를 통과해야 다시 띄움 |
| 재부팅 | 컨테이너, 방화벽, 스왑, cron, 데이터가 그대로 돌아옴 (약 1분) |

- 내 도메인으로 바꿀 때: VM의 `deploy/.env`에서 `API_DOMAIN`만 바꾸고 `sh deploy/jobs.sh up`
- VM을 새로 만들 때: `uv run deploy/oci_launch.py` (무료 자리가 날 때까지 요청, 파일 머리말 참고)

## 메모리 1GB 설정 (`SMALL_VM=1`)

`jobs.sh`가 `deploy/docker-compose.small.yml`을 얹음.

- 유사 사례 검색(bge-m3)과 사례 수집을 끔. 판정은 같고 "비슷한 실제 사례"만 빠짐
- 컨테이너 메모리 상한: DB 256MB, API 400MB, Caddy 64MB
- [자체 분류 모델](model.md)은 켬. API 약 245MB, VM 남은 메모리 약 420MB
  - 한 번에 하나만 실행. 2초 넘게 기다리면 그 요청은 규칙으로만 판정
  - `model.onnx`는 저장소에 없음. 개발 PC의 `backend/app/models/scam_clf/`에 두며, 없으면 [Hugging Face에서 받음](model.md)
  - 모델이 바뀌면 `upload.ps1`이 VM 안 확률을 개발 PC와 비교하고, 다르면 올리지 않음
- 상태 점검: 10분마다 `deploy/logs/status.log`. API 350MB 초과, 남은 메모리 150MB 미만, 응답 2초 초과, 디스크 85% 초과, 이틀 넘게 새 백업이 없으면 '경고'

## 서버 멈춤 알림

구글 서버가 5분마다 `/health`를 확인해 내 Gmail로 알림 ([deploy/uptime-alert.gs](../deploy/uptime-alert.gs), 무료). VM이 통째로 꺼져도 알림이 옴.

1. 알림을 받을 구글 계정으로 [script.google.com](https://script.google.com) → 새 프로젝트
2. 파일 내용을 통째로 붙여넣고 저장 → 함수 `setup` 실행 → 권한 허용
3. 시험 메일이 오고 `Scam Shield` 라벨이 붙으면 끝

- 두 번 이어서 실패하면 한 번, 살아나면 한 번만 보냄
- 끄기: 함수 `stop` 실행

## 로컬 측정

위험 URL 약 11.8만 건, 규칙·DB 경로만.

| 상황 | 메모리 최대 | 응답 시간 |
| --- | --- | --- |
| 위험 URL 목록 갱신 중 | 333MB (작업 컨테이너 포함) | - |
| 동시 100명, 쉬지 않고 1,000건 | 191MB, 강제 종료 없음 | p50 2.0초, p95 8.0초 |
| CPU 1개, 100명이 2초씩 쉬며 1,000건 | - | p50 70ms, p95 690ms |

- 메모리가 넉넉한 VM이면 `SMALL_VM=0`으로 두고 사례 검색까지 켬 (약 1.5GB 더 씀)

## 처음 배포

1. **VM 준비**: Ubuntu에 Docker 설치, 80·443 열기 (DB 포트는 열지 않음). 1GB VM이면 스왑 2GB
2. **키 파일 복사 (처음 한 번)**: `backend/.env`와 `deploy/.env`(`deploy/.env.example` 참고)를 VM에 올림. `DATABASE_URL`은 운영 compose가 VM 안 DB 주소로 덮어씀

   ```powershell
   ssh -i $HOME\.ssh\oracle-scam-shield ubuntu@<VM IP> "mkdir -p ~/scam-shield/backend ~/scam-shield/deploy"
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield backend\.env ubuntu@<VM IP>:~/scam-shield/backend/.env
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield deploy\.env ubuntu@<VM IP>:~/scam-shield/deploy/.env
   ```

3. **코드 올리고 실행**: `deploy/upload.ps1`을 PowerShell에서 실행 (Git Bash 불가). 코드를 고칠 때마다 다시 실행
   - `db/schema.sql`도 적용: 있는 데이터는 두고 새 표·열만 더함

   ```powershell
   .\deploy\upload.ps1 -Server ubuntu@<VM IP> -Key $HOME\.ssh\oracle-scam-shield
   ```

4. **데이터 옮기기 (선택)**: 로컬 DB의 위험 URL 목록과 사례를 덤프해 VM에서 복원. 복원 전에 지금 DB를 한 번 백업함

   ```powershell
   docker exec 111-db-1 pg_dump -U scam -d scam_shield -Fc -f /tmp/local.dump; docker cp 111-db-1:/tmp/local.dump local.dump
   ```

   ```powershell
   scp -i $HOME\.ssh\oracle-scam-shield local.dump ubuntu@<VM IP>:~/scam-shield/local.dump
   ```

   VM에서: `sh ~/scam-shield/deploy/jobs.sh restore ~/scam-shield/local.dump && docker compose -f ~/scam-shield/deploy/docker-compose.prod.yml restart api`

5. **주기 작업**: VM에서 `crontab ~/scam-shield/deploy/crontab` (줄바꿈은 LF여야 함)

   | 작업 | 주기 (한국 시각) |
   | --- | --- |
   | 위험 URL 목록 갱신 `sync-feeds` | 매일 03:17 |
   | 사기 사례 수집 `collect-cases` (1GB 설정에서는 건너뜀) | 매주 월 04:40 |
   | DB 백업 `backup` (`deploy/backups/`, 14일 보관) | 매일 02:05 |

   - 손으로 돌릴 때: `sh deploy/jobs.sh sync-feeds | collect-cases | backup | restore <파일>`. 로그는 `deploy/logs/`
   - 백업은 같은 VM 디스크에 있음. 일주일에 한 번쯤 이 PC로 내려받기 (`deploy/backups/vm/`, 최근 8개 보관)

     ```powershell
     .\deploy\pull-backup.ps1 -Server ubuntu@<VM IP> -Key $HOME\.ssh\oracle-scam-shield
     ```

6. **확장 빌드**: `npm run build`·`npm run zip`은 `extension/.env.production`의 운영 주소로, `npm run dev`는 `localhost:8000`으로 빌드

   ```powershell
   cd extension; npm run zip
   ```

## 보안·제한 설정

- **이미지**: `.env`, `.venv`, `.models`를 빼고, 루트가 아닌 사용자(uid 10001)로 실행
- **요청량 제한**: 설치 ID마다 분당 20회·하루 300회, 접속 IP마다 분당 120회·하루 3,000회 (설치 ID는 지어낼 수 있음). 기록은 메모리에만 둠
- **보안 헤더**: Caddy가 HSTS(1년), `nosniff`, `no-referrer`를 붙이고 `Server` 헤더를 숨김
- **접속 IP**: Caddy가 클라이언트가 보낸 `X-Forwarded-For`를 버리고 실제 접속 IP로 채움
- **본문 크기**: 64KB까지. Caddy(`request_body max_size`)와 API(`max_body_size`) 두 곳에서 막음 (413)
- **API 문서**: 운영에서는 `/docs`, `/openapi.json`을 닫음. 명세는 [openapi.json](openapi.json)

개인정보처리방침: [privacy.md](privacy.md), 공개 주소 `https://138-2-45-136.sslip.io/privacy`
