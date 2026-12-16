#!/bin/bash
# 검사를 통과한 현재 소스를 실행 중인 Studio에 적용합니다.
set -eu
cd "$(dirname "$0")"
if curl -fs http://127.0.0.1:8000/jobs | grep -qE '"state": ?"(진행 중|취소 중)"'; then
  echo '진행 중인 작업이 있습니다. 끝난 뒤 다시 실행하세요.' >&2
  exit 1
fi
./check.sh
(cd frontend && npm run build)
if systemctl --user is-active --quiet mingyu-studio-api; then
  systemctl --user restart mingyu-studio-api
fi
./start.sh
