#!/bin/sh
# deploy/check_model.ps1이 VM에서 부른다: 지금 떠 있는 api 컨테이너 안에서 새 모델 확률을 찍는다.
#   sh model_check.sh <임시 폴더>   (폴더에 model/, compare_probs.py, fresh_test.tsv)
set -eu
tmp="$1"
c=$(docker ps --filter name=api --format '{{.Names}}' | head -1)
if [ -z "$c" ]; then echo NO_API; exit 0; fi
docker cp "$tmp/." "$c:$tmp"
dir=$(docker exec "$c" python -c 'import app, os; print(os.path.dirname(os.path.dirname(app.__file__)))')
docker exec -w "$dir" "$c" python "$tmp/compare_probs.py" "$tmp/model" "$tmp/fresh_test.tsv" || true
docker exec -u root "$c" rm -rf "$tmp"
rm -rf "$tmp"
