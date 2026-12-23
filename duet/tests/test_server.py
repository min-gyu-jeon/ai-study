import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import agents
import orchestrator
import server
import storage


def mock_agent(agent, prompt):
    role = prompt.splitlines()[0]
    if role == "ROLE: plan":
        return '```json\n{"steps":[{"id":"s1","agent":"Codex","title":"calc 작성","files":["calc.py"]}]}\n```'
    if role == "ROLE: work":
        return json.dumps({"files": [{"path": "calc.py", "content": "def add(a, b):\n    return a + b\n"}],
                           "summary": "add 함수 작성"})
    return '{"ok": true, "issues": []}'


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "proj"
        self.root.mkdir()
        (self.root / "README.md").write_text("# demo\n")
        for patcher in (mock.patch.object(storage, "DB_PATH", Path(temp.name) / "jobs.db"),
                        mock.patch.object(server, "PROVIDERS", ("claude", "codex", "mock"))):
            patcher.start()
            self.addCleanup(patcher.stop)
        storage.init()
        agents.set_mock(mock_agent)
        self.addCleanup(agents.set_mock, None)

    def request(self, body, host=None, origin=None, token=None, method="POST", path="/api", raw=False):
        host = host or f"127.0.0.1:{self.port}"
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host, "Origin": origin if origin is not None else "http://" + host,
                   "X-Duet": server.TOKEN if token is None else token, "Content-Type": "application/json"}
        data = None if method == "GET" else (body if raw else json.dumps(body)).encode()
        conn.request(method, path, body=data, headers=headers)
        response = conn.getresponse()
        payload = response.read()
        conn.close()
        if response.status == 200 and response.getheader("Content-Type", "").startswith("application/json"):
            return response.status, json.loads(payload)
        return response.status, payload

    def api(self, **body):
        status, result = self.request(body)
        self.assertEqual(status, 200)
        return result

    def test_static_files(self):
        for path, mime in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
            conn.request("GET", path)
            response = conn.getresponse()
            response.read()
            conn.close()
            self.assertEqual(response.status, 200, path)
            self.assertTrue(response.getheader("Content-Type").startswith(mime))
            self.assertIn("frame-ancestors 'none'", response.getheader("Content-Security-Policy"))
        self.assertEqual(self.request(None, method="GET", path="/server.py")[0], 404)
        self.assertEqual(self.request(None, method="GET", host="evil.example")[0], 404)

    def test_security_checks(self):
        body = {"action": "startup"}
        self.assertEqual(self.request(body)[0], 200)
        self.assertEqual(self.request(body, host="localhost:9999")[0], 200)
        self.assertEqual(self.request(body, token="wrong")[0], 403)
        self.assertEqual(self.request(body, token="")[0], 403)
        self.assertEqual(self.request(body, origin="http://evil.example")[0], 403)
        self.assertEqual(self.request(body, host=f"evil.example:{self.port}")[0], 403)
        self.assertEqual(self.request(body, path="/other")[0], 403)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest("POST", "/api", skip_host=True)
        for key, value in (("Host", f"127.0.0.1:{self.port}"), ("Origin", f"http://127.0.0.1:{self.port}"),
                           ("Content-Length", "2")):
            conn.putheader(key, value)
        conn.putheader("X-Duet", "토큰".encode("utf-8"))
        conn.endheaders(b"{}")
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request("GET", "/favicon.ico")
        self.assertEqual(conn.getresponse().status, 204)
        conn.close()

    def test_readable_errors(self):
        self.assertIn("action", self.api()["error"])
        self.assertIn("JSON", self.request("nope", raw=True)[1]["error"])
        self.assertIn("알 수 없는", self.api(action="bogus", root=str(self.root))["error"])
        self.assertIn("시스템 폴더", self.api(action="files", root="/etc")["error"])
        self.assertIn("찾을 수 없", self.api(action="status", id="missing")["error"])
        self.assertIn("허용되지 않은", self.api(action="read", root=str(self.root), path="../x")["error"])
        team = [{"name": "X", "provider": "shell"}]
        self.assertIn("지원하지 않는", self.api(action="start", root=str(self.root), task="t", team=team)["error"])
        self.assertIn("작업 내용", self.api(action="start", root=str(self.root), task=" ",
                                         team=[{"name": "A", "provider": "mock"}])["error"])

    def test_team_validation(self):
        dup = [{"name": "A", "provider": "claude"}, {"name": "A", "provider": "codex"}]
        self.assertIn("중복", self.api(action="start", root=str(self.root), task="t", team=dup)["error"])
        self.assertIn("1~4", self.api(action="start", root=str(self.root), task="t", team=[])["error"])

    def test_full_job_with_mock_agents(self):
        root = str(self.root)
        self.assertEqual(self.api(action="files", root=root)["value"], ["README.md"])
        team = [{"name": "Claude", "provider": "mock"}, {"name": "Codex", "provider": "mock"}]
        job_id = self.api(action="start", root=root, task="add 함수를 만들어 줘", team=team,
                          test_command="python3 -c 'import calc; assert calc.add(2, 3) == 5'")["value"]
        self.assertIn("찾을 수 없", self.api(action="approve", id="missing")["error"])
        deadline = time.time() + 20
        approved = False
        while time.time() < deadline:
            job = self.api(action="status", id=job_id)["value"]
            if job["state"] == "approval" and not approved:
                self.assertEqual(job["approval"]["files"], ["calc.py"])
                self.assertEqual(job["approval"]["risky"], [])
                self.assertFalse((self.root / "__pycache__").exists())  # 승인 전에는 검증이 실행되지 않았다.
                self.assertIs(self.api(action="approve", id=job_id)["value"], True)
                approved = True
            if job["state"] in ("done", "failed", "cancelled"):
                break
            time.sleep(0.05)
        self.assertTrue(approved)
        self.assertEqual(job["state"], "done", job.get("error"))
        self.assertFalse(job["busy"])
        self.assertEqual(job["checks"][-1]["code"], 0)
        self.assertTrue(job["reviews"][-1]["ok"])
        self.assertEqual(job["reviews"][-1]["agent"], "Claude")
        self.assertIn("def add", self.api(action="read", root=root, path="calc.py")["value"])
        self.assertEqual([j["id"] for j in self.api(action="jobs", root=root)["value"]], [job_id])

        self.assertIs(self.api(action="rollback", id=job_id)["value"], True)
        self.assertFalse((self.root / "calc.py").exists())
        self.assertEqual(self.api(action="files", root=root)["value"], ["README.md"])

    def test_busy_port_exits_with_hint(self):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        try:
            with mock.patch.object(server, "PORT", sock.getsockname()[1]), \
                 mock.patch.object(server.os, "umask"), mock.patch.object(storage, "init") as init:
                with self.assertRaises(SystemExit) as caught:
                    server.main([])
            self.assertIn("DUET_PORT", str(caught.exception.code))
            init.assert_not_called()
        finally:
            sock.close()

    def test_local_host(self):
        for host in ("127.0.0.1:8780", "localhost:1"):
            self.assertTrue(server.local_host(host))
        for host in (None, "", "127.0.0.1", "0.0.0.0:80", "evil.example:80", "127.0.0.1.evil:80"):
            self.assertFalse(server.local_host(host), host)


if __name__ == "__main__":
    unittest.main()
