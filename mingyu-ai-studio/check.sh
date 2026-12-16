#!/bin/bash
# 백엔드 테스트와 화면 빌드를 확인합니다. 실행 중인 화면(frontend/dist)은 바꾸지 않습니다.
set -eu
cd "$(dirname "$0")"
.venv/bin/python -m unittest discover -s tests
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
(cd frontend && npx vite build --outDir "$out" --emptyOutDir --logLevel warn)
echo '검사 통과 · 적용하려면 ./deploy.sh'
