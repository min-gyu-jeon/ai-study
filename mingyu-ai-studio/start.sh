#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
docker compose up -d qwen4
if docker volume inspect mingyu-chat-models >/dev/null 2>&1; then
  docker compose up -d chat || echo '대화 모델을 시작하지 못해 기존 모델을 사용합니다.' >&2
fi
for name in api ui; do
 unit="mingyu-studio-$name"
 if systemctl --user is-active --quiet "$unit"; then continue; fi
 if [ "$name" = api ]; then
  cmd=("$PWD/.venv/bin/python" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000)
 else
  cmd=("$PWD/.venv/bin/python" -m http.server 3001 --bind 127.0.0.1 --directory "$PWD/frontend/dist")
 fi
 systemd-run --user --collect --unit="$unit" --working-directory="$PWD" --property=UMask=0077 "${cmd[@]}"
done
for i in {1..30}; do
 if curl -fs http://127.0.0.1:8000/jobs >/dev/null && curl -fs http://127.0.0.1:3001 >/dev/null; then
  echo 'http://localhost:3001'
  exit 0
 fi
 sleep .2
done
exit 1
