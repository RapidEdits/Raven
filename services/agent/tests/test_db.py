"""T-DB-01, T-DB-02."""

import sqlite3

import pytest

from raven_agent import db
from raven_agent.db import connect, migrate


def test_migrations_apply_and_are_idempotent(tmp_path):
    conn = connect(tmp_path / "r.db")
    assert migrate(conn) == ["0001_initial", "0002_documents", "0003_checkpoints", "0004_office_formats",
                             "0005_motion_graphics", "0006_video_editing", "0007_agents"]
    assert migrate(conn) == []
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"chats", "messages", "tasks", "task_events", "settings", "schema_migrations"} <= tables
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_foreign_keys_enforced(tmp_path):
    conn = connect(tmp_path / "r.db")
    migrate(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO messages (id, chat_id, role, text, created_at) VALUES ('m1', 'missing', 'user', 'x', 'now')"
        )


def test_motion_migration_keeps_existing_office_versions(tmp_path, monkeypatch):
    migrations = db._migration_files()
    monkeypatch.setattr(db, "_migration_files", lambda: migrations[:4])
    conn = connect(tmp_path / "r.db")
    migrate(conn)
    conn.execute("INSERT INTO chats VALUES ('chat_1', 'Office work', 'now', 'now', NULL)")
    conn.execute("INSERT INTO artifacts VALUES ('d_1', 'chat_1', 'document', 'Budget', 2, 'now', 'now', NULL, 'xlsx')")
    conn.executemany("INSERT INTO artifact_versions VALUES ('d_1', ?, '{}', ?, ?, NULL, 'saved', 'now')", [
        (1, "artifacts/d_1/budget-v1.xlsx", "old-hash"),
        (2, "artifacts/d_1/budget-v2.xlsx", "new-hash"),
    ])
    monkeypatch.setattr(db, "_migration_files", lambda: migrations)
    assert migrate(conn) == ["0005_motion_graphics", "0006_video_editing", "0007_agents"]
    assert tuple(conn.execute("SELECT format, current_version FROM artifacts").fetchone()) == ("xlsx", 2)
    rows = conn.execute("SELECT version, sha256, render_path FROM artifact_versions ORDER BY version").fetchall()
    assert [tuple(row) for row in rows] == [(1, "old-hash", None), (2, "new-hash", None)]
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_task_status_check_constraint(tmp_path):
    conn = connect(tmp_path / "r.db")
    migrate(conn)
    conn.execute("INSERT INTO chats VALUES ('c1', 't', 'now', 'now', NULL, NULL)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO tasks (id, chat_id, goal, status, created_at, updated_at) VALUES ('t1', 'c1', 'g', 'done', 'now', 'now')")
