#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if ! systemctl --user is-active --quiet mingyu-ai.service; then
    systemd-run --user --unit=mingyu-ai --collect --working-directory="$PWD" \
        --setenv=PATH="$PATH" /usr/bin/python3 -B web.py
fi
for attempt in {1..20}; do
    if curl -fs http://127.0.0.1:8501/list >/dev/null; then
        echo 'http://localhost:8501'
        exit 0
    fi
    sleep 0.25
done
echo '서버 시작 실패. journalctl --user -u mingyu-ai -n 20 으로 오류를 확인하세요.' >&2
exit 1
