"""SQLite에 전체 프로젝트 목록을 한 트랜잭션으로 저장한다."""
import sqlite3
from contextlib import closing

from ledger import add_revision

DEFAULT_PATH = "projects.sqlite3"


def _open(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("""CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, client TEXT NOT NULL,
        free_count INTEGER NOT NULL, fee INTEGER NOT NULL, created_at TEXT
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS revisions (
        project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        id INTEGER NOT NULL, request_date TEXT NOT NULL,
        description TEXT NOT NULL, approved INTEGER NOT NULL,
        PRIMARY KEY (project_id, id)
    )""")
    if not any(row["name"] == "created_at" for row in db.execute("PRAGMA table_info(projects)")):
        db.execute("ALTER TABLE projects ADD COLUMN created_at TEXT")
    return db


def save_projects(path, projects):
    """전달받은 전체 목록으로 기존 목록을 교체한다."""
    with closing(_open(path)) as db, db:
        db.execute("DELETE FROM projects")
        for project in projects:
            db.execute("""INSERT INTO projects (id, name, client, free_count, fee, created_at)
                          VALUES (:id, :name, :client, :free_count, :fee, :created_at)""",
                       {"created_at": None, **project})
            db.executemany(
                """INSERT INTO revisions
                   (project_id, id, request_date, description, approved)
                   VALUES (?, ?, ?, ?, ?)""",
                ((project["id"], r["id"], r["request_date"], r["description"],
                  r["approved"]) for r in project["revisions"]),
            )


def load_projects(path=DEFAULT_PATH):
    """계약과 회차 순서에서 무료 여부와 금액을 다시 계산한다."""
    with closing(_open(path)) as db, db:
        db.execute("BEGIN")
        projects = {}
        for row in db.execute("SELECT * FROM projects ORDER BY rowid"):
            project = dict(row, revisions=[])
            if project["created_at"] is None:
                del project["created_at"]
            projects[row["id"]] = project
        for row in db.execute("SELECT * FROM revisions ORDER BY project_id, id"):
            project = projects[row["project_id"]]
            revision = add_revision(project, row["description"], row["request_date"])
            revision["approved"] = bool(row["approved"])
        return list(projects.values())
