"""GET/POST /api/projects, GET /api/projects/{id}
GET/POST /api/projects/{id}/revisions
GET/PATCH/PUT/DELETE /api/projects/{id}/revisions/{회차}
승인 변경은 PATCH {"approved": true}. 삭제 후에는 회차를 다시 조회한다.
"""
import json
import re
import sqlite3
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock

from ledger import add_revision, approve_revision, create_project, summarize
from storage import DEFAULT_PATH, load_projects, save_projects

ROOT = Path(__file__).resolve().parent
ROUTE = re.compile(r"/api/projects(?:/([^/]+)(?:/(revisions)(?:/([1-9][0-9]*))?)?)?/?")
PROJECT = {"name", "client", "free_count", "fee"}
REVISION = {"description", "request_date"}


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def view(project):
    # 저장 모듈에서 유지하는 계약 필드만 노출한다.
    return {**{key: project[key] for key in PROJECT | {"id", "revisions"}},
            "summary": summarize(project)}


def validate(data, allowed, required=()):
    if not isinstance(data, dict) or not data:
        raise ValueError("비어 있지 않은 JSON 객체를 보내세요.")
    if data.keys() - allowed:
        raise ValueError("허용 항목은 " + ", ".join(sorted(allowed)) + "입니다.")
    for key in required:
        if key not in data:
            raise ValueError(f"{key} 항목이 필요합니다.")
    for key in ("description", "name", "client"):
        if key in data:
            if not isinstance(data[key], str) or not data[key].strip():
                raise ValueError(f"{key}에 내용을 입력하세요.")
            data[key] = data[key].strip()
    if "approved" in data and type(data["approved"]) is not bool:
        raise ValueError("approved는 true 또는 false여야 합니다.")
    if "request_date" in data:
        day = data["request_date"]
        try:
            if date.fromisoformat(day).isoformat() != day:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("request_date에 유효한 날짜(YYYY-MM-DD)를 입력하세요.") from None


def remove_revision(project, item):
    old = project["revisions"]
    old.remove(item)
    project["revisions"] = []
    for previous in old:
        new = add_revision(project, previous["description"], previous["request_date"])
        if previous["amount"] == new["amount"]:
            new["approved"] = previous["approved"]


def dispatch(method, route, data, projects):
    pid, collection, number = route.groups()
    if not pid:
        if method == "GET":
            return [view(p) for p in projects]
        if method == "POST":
            validate(data, PROJECT, PROJECT)
            project = create_project(**data)
            projects.append(project)
            return view(project)
    else:
        project = next((p for p in projects if p["id"] == pid), None)
        if project is None:
            raise Problem(404, "프로젝트를 찾을 수 없습니다.")
        items = project["revisions"]
        if number:
            item = next((r for r in items if str(r["id"]) == number), None)
            if item is None:
                raise Problem(404, "해당 수정 회차가 없습니다.")
            if method == "GET":
                return item
            if method == "DELETE":
                remove_revision(project, item)
                return view(project)
            if method in ("PATCH", "PUT"):
                validate(data, REVISION | {"approved"})
                if any(data[k] != item[k] for k in REVISION & data.keys()):
                    item["approved"] = False
                if data.get("approved"):
                    approve_revision(project, item["id"])
                item.update(data)
                return item
        elif method == "GET":
            return items if collection else view(project)
        elif collection and method == "POST":
            validate(data, REVISION, ("description",))
            return add_revision(project, **data)
    raise Problem(405, "이 경로에서 지원하지 않는 요청 방식입니다.")


class Handler(BaseHTTPRequestHandler):
    def read_data(self):
        if self.headers.get_content_type() != "application/json":
            raise Problem(415, "Content-Type을 application/json으로 지정하세요.")
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch("[0-9]{1,10}", length):
            raise Problem(400, "Content-Length가 올바르지 않습니다.")
        if int(length) > 1048576:
            raise Problem(413, "요청 크기는 1MB 이하여야 합니다.")
        try:
            data = json.loads(self.rfile.read(int(length)).decode())
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
            return data
        except (ValueError, RecursionError):
            raise Problem(400, "UTF-8 JSON 형식을 확인하세요.") from None

    def request_api(self, path):
        route = ROUTE.fullmatch(path)
        if not route:
            raise Problem(404, "경로를 찾을 수 없습니다.")
        data = self.read_data() if self.command in ("POST", "PATCH", "PUT") else None
        with self.server.lock:
            projects = load_projects(self.server.db)
            try:
                result = dispatch(self.command, route, data, projects)
            except ValueError as exc:
                raise Problem(400, str(exc)) from exc
            if self.command != "GET":
                save_projects(self.server.db, projects)
            return result

    def respond(self, status, body, mime):
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def handle_request(self):
        path = self.path.partition("?")[0]
        try:
            port = self.server.server_port
            if self.headers.get("Host") not in (f"localhost:{port}", f"127.0.0.1:{port}"):
                raise Problem(403, "로컬 주소로 접속하세요.")
            if self.command == "GET" and path in ("/", "/index.html"):
                return self.respond(200, (ROOT / "index.html").read_bytes(), "text/html")
            assets = {"/app.js": "text/javascript", "/approval.js": "text/javascript", "/styles.css": "text/css"}
            if self.command == "GET" and path in assets:
                return self.respond(200, (ROOT / path[1:]).read_bytes(), assets[path])
            result = self.request_api(path)
            status = 201 if self.command == "POST" else 200
        except Problem as exc:
            status, result = exc.status, {"error": str(exc)}
        except (sqlite3.Error, OSError):
            status, result = 500, {"error": "파일을 읽거나 저장할 수 없습니다."}
        self.respond(status, json.dumps(result, ensure_ascii=False).encode(), "application/json")

    do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = handle_request


def make_server(port=8765, db=ROOT / DEFAULT_PATH):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.db = db
    server.lock = Lock()
    return server


if __name__ == "__main__":
    with make_server() as server:
        print(f"http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
