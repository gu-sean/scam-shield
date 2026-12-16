#!/bin/sh
# 운영 VM에서 주기 작업과 DB 백업·복원을 돌린다. cron이 부르거나 손으로 부른다 (deploy/crontab 참고).
#   sh deploy/jobs.sh up                코드를 다시 빌드해 띄운다 (deploy/upload.ps1 이 부름)
#   sh deploy/jobs.sh sync-feeds        위험 URL 목록(URLhaus) 갱신 (매일)
#   sh deploy/jobs.sh collect-cases     정책브리핑 사기 사례 수집 (매주, 처음이면 모델 2.3GB를 받음)
#   sh deploy/jobs.sh backup            DB를 deploy/backups/ 에 덤프하고 14일 지난 덤프는 지운다 (매일)
#   sh deploy/jobs.sh restore <파일>     덤프를 DB에 되살린다 (로컬 DB를 처음 옮길 때, 사고 났을 때)
# deploy/.env 에 SMALL_VM=1 이 있으면 메모리 1GB용 설정(docker-compose.small.yml)을 얹는다.
set -eu
# restore에 준 파일 경로는 부른 곳 기준이므로, 디렉터리를 옮기기 전에 절대 경로로 바꿔 둔다
if [ "${1:-}" = restore ] && [ -n "${2:-}" ]; then
  case "$2" in /*) ;; *) set -- "$1" "$PWD/$2" ;; esac
fi
cd "$(dirname "$0")"
small=""
if [ -f .env ] && grep -qx 'SMALL_VM=1' .env; then small="-f docker-compose.small.yml"; fi
# shellcheck disable=SC2086  # small은 비었거나 두 낱말이라 일부러 나눈다
compose() { docker compose -f docker-compose.prod.yml $small "$@"; }

case "${1:-}" in
  up)
    compose up -d --build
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
    # 덤프가 끝까지 되었을 때만 이름을 붙인다 (중간에 실패한 파일이 최신 백업처럼 남지 않게)
    compose exec -T db pg_dump -U scam -d scam_shield -Fc > "$out.part"
    mv "$out.part" "$out"
    find backups -name 'scam_shield-*.dump' -mtime +14 -delete
    echo "백업: $out ($(du -h "$out" | cut -f1))"
    ;;
  restore)
    file="${2:?복원할 덤프 파일을 주세요: sh deploy/jobs.sh restore backups/xxx.dump}"
    # 덮어쓰기 전에 지금 상태를 한 번 더 백업한다
    sh ./jobs.sh backup
    # --clean은 제약조건이 쓰는 인덱스를 먼저 지우려다 실패하므로, 스키마를 통째로 비우고 다시 넣는다
    compose exec -T db psql -U scam -d scam_shield -q -v ON_ERROR_STOP=1 \
      -c "DROP SCHEMA public CASCADE" -c "CREATE SCHEMA public AUTHORIZATION scam"
    compose exec -T db pg_restore -U scam -d scam_shield --no-owner --exit-on-error < "$file"
    echo "복원: $file"
    ;;
  *)
    sed -n '2,9p' "$0"
    exit 2
    ;;
esac
