"""Duet 로컬 서버. python3 server.py [프로젝트경로]"""
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import orchestrator
import storage
import workspace

PORT = int(os.environ.get("DUET_PORT", "8780"))
TOKEN = secrets.token_urlsafe(32)
STATIC = Path(__file__).resolve().parent / "static"
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css"), "/font.css": ("font.css", "text/css"),
         "/fonts/figtree-0.woff2": ("fonts/figtree-0.woff2", "font/woff2"), "/OFL.txt": ("OFL.txt", "text/plain")}
START_ROOT = ""
PROVIDERS = ("claude", "codex")


def local_host(host):
    name, _, port = (host or "").rpartition(":")
    return name in ("127.0.0.1", "localhost") and port.isdigit()


def _team(team):
    if not isinstance(team, list) or not 1 <= len(team) <= 4:
        raise ValueError("참여 에이전트를 1~4명 선택하세요.")
    clean, names = [], set()
    for agent in team:
        if not isinstance(agent, dict):
            raise ValueError("에이전트 형식 오류")
        name = str(agent.get("name", "")).strip()
        provider = agent.get("provider")
        if not name or name in names or len(name) > 40:
            raise ValueError("에이전트 이름이 비었거나 중복됐습니다.")
        if provider not in PROVIDERS:
            raise ValueError("지원하지 않는 에이전트 · " + str(provider))
        names.add(name)
        clean.append({"name": name, "provider": provider, "model": str(agent.get("model", "")).strip()[:80]})
    return clean


def _job(job_id, root=None):
    if not isinstance(job_id, str) or not job_id:
        raise ValueError("작업 id가 필요합니다.")
    job = storage.load_job(job_id)
    if root is not None and job["root"] != root:
        raise ValueError("다른 프로젝트의 작업입니다.")
    return job


def api(data):
    if not isinstance(data, dict) or not isinstance(data.get("action"), str):
        raise ValueError("요청 형식 오류 · action 필요")
    action = data["action"]
    if action == "startup":
        return {"root": START_ROOT, "busy": orchestrator.busy()}
    if action == "status":
        job = _job(data.get("id"))
        return dict(job, busy=orchestrator.busy())
    if action == "cancel":
        _job(data.get("id"))
        orchestrator.cancel(data["id"])
        return True
    if action == "approve":
        _job(data.get("id"))
        orchestrator.approve(data["id"])
        return True
    if action == "rollback":
        _job(data.get("id"))
        orchestrator.rollback(data["id"])
        return True
    root = workspace.check_root(data.get("root", ""))
    if action == "files":
        return workspace.list_files(root)
    if action == "read":
        return workspace.read_file(root, data.get("path", ""))
    if action == "jobs":
        return storage.list_jobs(root)
    if action == "start":
        task = data.get("task")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("작업 내용을 입력하세요.")
        if len(task) > 20000:
            raise ValueError("작업 내용이 너무 깁니다.")
        test_command = data.get("test_command") or ""
        if not isinstance(test_command, str) or len(test_command) > 2000 or "\0" in test_command:
            raise ValueError("테스트 명령 형식 오류")
        return orchestrator.start(root, task.strip(), _team(data.get("team")), test_command.strip())
    raise ValueError("알 수 없는 요청 · " + action)


class Handler(BaseHTTPRequestHandler):
    timeout = 30
    server_version = "Duet"
    sys_version = ""

    def log_message(self, *args):
        pass

    def _send(self, status, body=b"", mime="text/plain"):
        self.send_response(status)
        self.send_header("Content-Type", mime if mime.startswith("font/") else mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        if self.path == "/favicon.ico":
            return self._send(204)
        if not local_host(self.headers.get("Host")) or self.path not in FILES:
            return self._send(404, b"not found")
        name, mime = FILES[self.path]
        self._send(200, (STATIC / name).read_bytes(), mime)

    def do_POST(self):
        host = self.headers.get("Host")
        if (self.path != "/api" or not local_host(host) or self.headers.get("Origin") != "http://" + host
                or not secrets.compare_digest((self.headers.get("X-Duet") or "").encode(), TOKEN.encode())):
            return self._send(403, b"forbidden")
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 1_000_000:
                raise ValueError("요청 크기 오류")
            result = {"value": api(json.loads(self.rfile.read(size)))}
        except json.JSONDecodeError:
            result = {"error": "요청 JSON 형식 오류"}
        except ValueError as exc:
            result = {"error": str(exc) or "요청 처리 실패"}
        except Exception as exc:  # 예상하지 못한 오류도 화면에 보여 준다.
            result = {"error": f"서버 오류 · {type(exc).__name__}: {exc}"}
        self._send(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")


def main(argv=None):
    global START_ROOT
    argv = sys.argv[1:] if argv is None else argv
    os.umask(0o077)
    if argv:
        START_ROOT = workspace.check_root(argv[0])
    try:
        server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        sys.exit(f"Duet: 127.0.0.1:{PORT} 포트를 열 수 없습니다 ({exc.strerror}). "
                 f"DUET_PORT=8781 python3 server.py 처럼 다른 포트를 지정하세요.")
    storage.init()
    print(f"Duet · 개인 접속 주소 (공유 금지) http://127.0.0.1:{PORT}/#{TOKEN}", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
