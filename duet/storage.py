"""작업 기록을 SQLite에 JSON으로 보관한다. 호출마다 새 연결을 연다."""
import contextlib
import fcntl
import json
import sqlite3
import time
from pathlib import Path

DB_PATH = Path.home() / ".duet" / "jobs.db"
FINAL = ("done", "failed", "cancelled")


_server_locks = {}


def acquire():
    path = Path(DB_PATH).resolve().with_name("server.lock")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path in _server_locks:
        return
    handle = path.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise ValueError("다른 Duet 서버가 이미 실행 중입니다.") from exc
    except BaseException:
        handle.close()
        raise
    _server_locks[path] = handle


def _connect():
    path = Path(DB_PATH)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init():
    with contextlib.closing(_connect()) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, root TEXT NOT NULL, "
                     "state TEXT NOT NULL, created REAL NOT NULL, updated REAL NOT NULL, body TEXT NOT NULL)")
        conn.execute("CREATE INDEX IF NOT EXISTS jobs_root ON jobs(root, created)")
        rows = conn.execute("SELECT body FROM jobs WHERE state NOT IN (?,?,?)", FINAL).fetchall()
    for (body,) in rows:
        job = json.loads(body)
        for span in job.get("spans", []):
            if span["end"] is None:
                span["end"] = job["updated"]
        job["approval"] = None
        job["state"] = "failed"
        job["error"] = "서버 재시작으로 중단"
        job.setdefault("events", []).append([time.time(), "Duet", "서버 재시작으로 중단"])
        save_job(job)


def save_job(job):
    job["updated"] = time.time()
    job.setdefault("created", job["updated"])
    with contextlib.closing(_connect()) as conn, conn:
        conn.execute("INSERT INTO jobs (id, root, state, created, updated, body) VALUES (?,?,?,?,?,?) "
                     "ON CONFLICT(id) DO UPDATE SET state=excluded.state, updated=excluded.updated, body=excluded.body",
                     (job["id"], job["root"], job["state"], job["created"], job["updated"],
                      json.dumps(job, ensure_ascii=False)))


def load_job(job_id):
    with contextlib.closing(_connect()) as conn, conn:
        row = conn.execute("SELECT body FROM jobs WHERE id=?", (job_id,)).fetchone()
    if not row:
        raise ValueError("작업을 찾을 수 없습니다.")
    return json.loads(row[0])


def list_jobs(root):
    with contextlib.closing(_connect()) as conn, conn:
        rows = conn.execute("SELECT body FROM jobs WHERE root=? ORDER BY created DESC LIMIT 30", (root,)).fetchall()
    jobs = [json.loads(body) for (body,) in rows]
    return [
        dict({key: job.get(key) for key in ("id", "task", "state", "created", "updated")},
             rolled_back=job.get("rolled_back", False),
             changed=sum(change["before"] != change["after"]
                         for change in job.get("changes", {}).values()))
        for job in jobs
    ]


def delete_job(job_id):
    with contextlib.closing(_connect()) as conn, conn:
        if not conn.execute("DELETE FROM jobs WHERE id=?", (job_id,)).rowcount:
            raise ValueError("작업을 찾을 수 없습니다.")
