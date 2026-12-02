"""Transactional local project store. A single API process owns background jobs."""

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException


def directory():
    target = Path(
        os.environ.get("FIELDNOTE_DATA_DIR", Path(__file__).resolve().parents[1] / ".fieldnote")
    ).resolve()
    if target.is_relative_to(Path(__file__).resolve().parents[1] / "web"):
        raise ValueError("Choose a data directory outside the frontend.")
    return target


def uid():
    return uuid4().hex


@contextmanager
def connect():
    root = directory()
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "workspace.sqlite", timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def require(db, table, item, project_id):
    if table not in {"projects", "folders", "documents", "runs", "reports"}:
        raise ValueError("Unknown resource")
    if table == "projects":
        row = db.execute(
            "SELECT * FROM projects WHERE id=? AND id=?", (item, project_id)
        ).fetchone()
    else:
        row = db.execute(
            f"SELECT * FROM {table} WHERE id=? AND project_id=?", (item, project_id)
        ).fetchone()
    if not row:
        raise HTTPException(404, "Resource unavailable in this project")
    return dict(row)


def migrate():
    from .documents import SCHEMA

    with connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > 3:
            raise RuntimeError("Workspace needs a newer Fieldnote version")
        if version == 0:
            db.executescript(
                """
            BEGIN IMMEDIATE;
            CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE folders(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
                folder_id TEXT REFERENCES folders ON DELETE CASCADE, name TEXT NOT NULL);
            CREATE TABLE runs(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
                folder_id TEXT REFERENCES folders ON DELETE SET NULL, query TEXT NOT NULL, status TEXT NOT NULL,
                config TEXT NOT NULL, plan TEXT NOT NULL DEFAULT '[]', error TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE events(seq INTEGER PRIMARY KEY, run_id TEXT NOT NULL REFERENCES runs ON DELETE CASCADE,
                stage TEXT NOT NULL, elapsed REAL, created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE decisions(run_id TEXT PRIMARY KEY REFERENCES runs ON DELETE CASCADE, payload TEXT NOT NULL,
                created TEXT DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE reports(id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE,
                folder_id TEXT REFERENCES folders ON DELETE SET NULL, title TEXT NOT NULL, payload TEXT NOT NULL,
                created TEXT DEFAULT CURRENT_TIMESTAMP);
            """
                + SCHEMA
                + """
            PRAGMA user_version=1;
            COMMIT;
            """
            )
        if version < 2:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE import_receipts(
                    report_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL REFERENCES projects ON DELETE CASCADE
                );
                INSERT INTO import_receipts(report_id,project_id)
                    SELECT id,project_id FROM reports WHERE length(id)=64;
                PRAGMA user_version=2;
                COMMIT;
            """)
        if version < 3:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE stage_usage(run_id TEXT NOT NULL REFERENCES runs ON DELETE CASCADE,
                    stage TEXT NOT NULL, elapsed REAL NOT NULL, usage TEXT NOT NULL);
                CREATE INDEX stage_usage_by_run ON stage_usage(run_id);
                PRAGMA user_version=3;
                COMMIT;
            """)
