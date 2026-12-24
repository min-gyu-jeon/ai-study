"""Duet 로컬 서버. python3 server.py [프로젝트경로]"""
import json
import os
import secrets
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agents
import orchestrator
import storage
import workspace

PORT = int(os.environ.get("DUET_PORT", "8780"))
TOKEN = secrets.token_urlsafe(32)
STATIC = Path(__file__).resolve().parent / "static"
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".txt": "text/plain"}
# static 폴더에 있는 파일만 제공한다. 요청 경로로 파일을 찾지 않으므로 폴더 밖은 열 수 없다.
FILES = {"/" + path.relative_to(STATIC).as_posix(): (path, MIME[path.suffix])
         for path in STATIC.rglob("*") if path.is_file() and path.suffix in MIME}
FILES["/"] = FILES.pop("/index.html")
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


def _job(job_id):
    if not isinstance(job_id, str) or not job_id:
        raise ValueError("작업 id가 필요합니다.")
    return storage.load_job(job_id)


def _text(data, key, limit, missing):
    value = data.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(missing)
    if len(value) > limit:
        raise ValueError(f"{limit}자 이하로 줄여 주세요.")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("저장할 수 없는 문자가 들어 있습니다.") from None
    return value.strip()


def _on_job(run):
    """작업 id를 확인한 뒤 run(id)를 부르는 동작을 만든다."""
    def action(data):
        job_id = _job(data.get("id"))["id"]
        result = run(job_id)
        return True if result is None else result
    return action


def _in_root(run):
    """프로젝트 폴더를 확인한 뒤 run(root, data)를 부르는 동작을 만든다."""
    return lambda data: run(workspace.check_root(data.get("root", "")), data)


def _startup(data):
    active = orchestrator.active()
    return {"root": START_ROOT, "busy": bool(active), "active": active, "location": str(workspace.BASE.parent)}


def _status(data):
    return dict(_job(data.get("id")), busy=orchestrator.busy())


def _gate(data):
    return _text(data, "gate", 64, "확인 요청 번호가 필요합니다. 화면을 새로 고치세요.")


def _approve(data):
    orchestrator.approve(_job(data.get("id"))["id"], _gate(data))
    return True


def _revise(data):
    note = _text(data, "note", 4000, "계획에서 바꿀 점을 적으세요.")
    orchestrator.revise(_job(data.get("id"))["id"], note, _gate(data))
    return True


def _start_options(data):
    """기존 프로젝트와 새 프로젝트가 함께 쓰는 입력을 확인한다."""
    task = _text(data, "task", 20000, "작업 내용을 입력하세요.")
    test_command = data.get("test_command") or ""
    if not isinstance(test_command, str) or len(test_command) > 2000 or "\0" in test_command:
        raise ValueError("검증 명령 형식 오류")
    confirm_plan = data.get("confirm_plan", False)
    if type(confirm_plan) is not bool:
        raise ValueError("계획 확인 여부 형식 오류")
    parent = data.get("parent", "")
    if not isinstance(parent, str):
        raise ValueError("이전 작업 id 형식 오류")
    return dict(task=task, team=_team(data.get("team")), test_command=test_command.strip(),
                confirm_plan=confirm_plan, parent=parent)


def _start(root, data):
    return orchestrator.start(root, **_start_options(data))


def _create(data):
    options = _start_options(data)
    if options.pop("parent"):
        raise ValueError("새 프로젝트는 이전 작업에 이어서 만들 수 없습니다.")
    if orchestrator.busy():
        raise ValueError("진행 중인 작업이 있습니다.")
    root = workspace.create_project(data.get("location"), data.get("name"))
    return orchestrator.start(root, **options, new_project=True)


# 새 동작은 여기에 한 줄을 더하고 CONTRACT.md의 표에 적는다.
ACTIONS = {
    "startup": _startup,
    "agents": lambda data: agents.status(),
    "status": _status,
    "cancel": _on_job(orchestrator.cancel),
    "approve": _approve,
    "revise": _revise,
    "rollback": _on_job(orchestrator.rollback),
    "delete": _on_job(orchestrator.delete),
    "patch": _on_job(orchestrator.patch),
    "files": _in_root(lambda root, data: workspace.list_files(root)),
    "read": _in_root(lambda root, data: workspace.read_file(root, data.get("path", ""))),
    "jobs": _in_root(lambda root, data: storage.list_jobs(root)),
    "start": _in_root(_start),
    "create": _create,
}


def api(data):
    if not isinstance(data, dict) or not isinstance(data.get("action"), str):
        raise ValueError("요청 형식 오류 · action 필요")
    action = ACTIONS.get(data["action"])
    if action is None:
        raise ValueError("알 수 없는 요청 · " + data["action"])
    return action(data)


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
        path, mime = FILES[self.path]
        self._send(200, path.read_bytes(), mime)

    def do_POST(self):
        host = self.headers.get("Host")
        if (self.path != "/api" or not local_host(host) or self.headers.get("Origin") != "http://" + host
                or not secrets.compare_digest((self.headers.get("X-Duet") or "").encode(), TOKEN.encode())):
            return self._send(403, b"forbidden")
        try:
            length = self.headers.get("Content-Length") or ""
            size = int(length) if length.isascii() and length.isdigit() else 0
            if not 0 < size <= 1_000_000:
                raise ValueError("요청 크기 오류")
            result = {"value": api(json.loads(self.rfile.read(size)))}
        except (json.JSONDecodeError, UnicodeDecodeError):
            result = {"error": "요청 JSON 형식 오류"}
        except ValueError as exc:
            result = {"error": str(exc) or "요청 처리 실패"}
        except Exception as exc:  # 예상하지 못한 오류도 화면에 보여 준다.
            result = {"error": f"서버 오류 · {type(exc).__name__}: {exc}"}
        self._send(200, json.dumps(result, ensure_ascii=False).encode("utf-8", "replace"), "application/json")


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
    try:
        storage.acquire()  # init이 다른 서버의 진행 중인 작업을 중단 처리하지 않도록 먼저 잠근다.
    except ValueError as exc:
        server.server_close()
        sys.exit(f"Duet: {exc} 먼저 켠 터미널의 주소를 사용하거나 그 서버를 끄고 다시 실행하세요.")
    storage.init()
    print(f"Duet · 개인 접속 주소 (공유 금지) http://127.0.0.1:{PORT}/#{TOKEN}", flush=True)
    with server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
