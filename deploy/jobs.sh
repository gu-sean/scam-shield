#!/bin/sh
# 운영 VM에서 주기 작업과 DB 백업·복원을 돌림. cron이 부르거나 손으로 부름 (deploy/crontab 참고).
#   sh deploy/jobs.sh up                코드를 다시 빌드해 띄움 (deploy/upload.ps1 이 부름)
#   sh deploy/jobs.sh sync-feeds        위험 URL 목록(URLhaus) 갱신 (매일)
#   sh deploy/jobs.sh collect-cases     정책브리핑 사기 사례 수집 (매주, 처음이면 모델 2.3GB를 받음)
#   sh deploy/jobs.sh backup            DB를 deploy/backups/ 에 덤프하고 14일 지난 덤프는 지움 (매일)
#   sh deploy/jobs.sh restore <파일>     덤프를 DB에 되살림 (로컬 DB를 처음 옮길 때, 사고 났을 때)
#   sh deploy/jobs.sh status            API 메모리·VM 남은 메모리·디스크·응답 시간·백업을 한 줄로 남기고, 넘치면 '경고' (10분마다)
# deploy/.env 에 SMALL_VM=1 이 있으면 메모리 1GB용 설정(docker-compose.small.yml)을 얹음
set -eu
# restore에 준 파일 경로는 부른 곳 기준이므로, 디렉터리를 옮기기 전에 절대 경로로 바꿔 둠
if [ "${1:-}" = restore ] && [ -n "${2:-}" ]; then
  case "$2" in /*) ;; *) set -- "$1" "$PWD/$2" ;; esac
fi
cd "$(dirname "$0")"
small=""
if [ -f .env ] && grep -qx 'SMALL_VM=1' .env; then small="-f docker-compose.small.yml"; fi
# shellcheck disable=SC2086  # small은 비었거나 두 낱말이라 일부러 나눔
compose() { docker compose -f docker-compose.prod.yml $small "$@"; }

case "${1:-}" in
  up)
    # 이미 있는 DB에도 새 표·열을 만듦 (schema.sql은 여러 번 실행해도 안전). API보다 먼저 해야 새 코드가 새 표를 씀
    compose up -d --wait db
    compose exec -T db psql -U scam -d scam_shield -q -v ON_ERROR_STOP=1 < ../db/schema.sql
    compose up -d --build
    # Caddyfile은 파일 하나만 연결해서, 올리기로 파일이 바뀌면 컨테이너는 바뀌기 전 것을 봄. 다시 띄워 새 설정을 읽힘 (1~2초)
    # 설정이 그대로면 띄운 채 둠: 앞단이 살아 있어야 API가 다시 뜨는 동안 들어온 요청을 붙잡아 둠
    if ! compose exec -T caddy cat /etc/caddy/Caddyfile 2>/dev/null | cmp -s - Caddyfile; then
      # 새 설정이 틀렸으면 여기서 멈춤 (set -e). 돌고 있는 앞단은 예전 설정 그대로 남음
      compose run --rm -T --no-deps caddy caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
      compose restart caddy
    fi
    compose ps
    ;;
  sync-feeds)
    compose run --rm -T api python -m app.jobs.sync_feeds
    ;;
  collect-cases)
    if [ -n "$small" ]; then
      echo "SMALL_VM=1 이라 사례 수집을 건너뜁니다 (bge-m3 임베딩에 메모리 약 1.5GB가 필요)"
      exit 0
    fi
    compose run --rm -T -e HF_HUB_DISABLE_PROGRESS_BARS=1 api python -m app.jobs.collect_cases --pages "${2:-2}"
    ;;
  backup)
    mkdir -p backups
    out="backups/scam_shield-$(date +%Y%m%d-%H%M).dump"
    # 덤프가 끝까지 되었을 때만 이름을 붙임 (중간에 실패한 파일이 최신 백업처럼 남지 않게)
    compose exec -T db pg_dump -U scam -d scam_shield -Fc > "$out.part"
    mv "$out.part" "$out"
    find backups -name 'scam_shield-*.dump' -mtime +14 -delete
    echo "백업: $out ($(du -h "$out" | cut -f1))"
    ;;
  restore)
    file="${2:?복원할 덤프 파일을 주세요: sh deploy/jobs.sh restore backups/xxx.dump}"
    # 덮어쓰기 전에 지금 상태를 한 번 더 백업함
    sh ./jobs.sh backup
    # --clean은 제약조건이 쓰는 인덱스를 먼저 지우려다 실패하므로, 스키마를 통째로 비우고 다시 넣음
    compose exec -T db psql -U scam -d scam_shield -q -v ON_ERROR_STOP=1 \
      -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public AUTHORIZATION scam"
    compose exec -T db pg_restore -U scam -d scam_shield --no-owner --exit-on-error < "$file"
    echo "복원: $file"
    ;;
  status)
    # API 컨테이너 상한 400MB, 모델을 읽은 평상시 약 230~270MB
    api_mb=$(docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' | awk '/api/ {v=$2; u=v; gsub(/[0-9.]/,"",u); gsub(/[A-Za-z]/,"",v); if (u=="GiB") v*=1024; if (u=="KiB") v/=1024; printf "%d", v; exit}')
    free_mb=$(free -m | awk '/^Mem:/ {print $7}')
    ms=$(compose exec -T api python -c "import time,urllib.request as u; s=time.time(); u.urlopen('http://localhost:8000/health',timeout=10).read(); print(int((time.time()-s)*1000))" 2>/dev/null || echo 99999)
    warn=""
    [ "${api_mb:-0}" -gt 350 ] && warn="$warn API메모리"
    [ "${free_mb:-0}" -lt 150 ] && warn="$warn VM메모리"
    [ "$ms" -gt 2000 ] && warn="$warn 응답"
    # 디스크가 차면 DB가 멈춤. 백업은 매일 만드므로 이틀 넘게 새 덤프가 없으면 실패하고 있는 것임
    disk=$(df -P . | awk 'NR==2 {sub(/%/,"",$5); print $5}')
    [ "${disk:-0}" -gt 85 ] && warn="$warn 디스크"
    [ -z "$(find backups -name 'scam_shield-*.dump' -mtime -2 2>/dev/null | head -1)" ] && warn="$warn 백업"
    echo "$(date '+%F %T') api ${api_mb:-?}MB, VM 남은 ${free_mb:-?}MB, 디스크 ${disk:-?}%, health ${ms}ms${warn:+  경고:$warn}"
    [ -z "$warn" ]
    ;;
  *)
    sed -n '2,10p' "$0"
    exit 2
    ;;
esac
