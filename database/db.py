import sqlite3
from pathlib import Path

DB_PATH = Path.home() / ".prodapp" / "data.db"

# Each entry is (version, sql). Append new entries here for future schema changes.
# Never edit or remove existing entries — that would break existing databases.
_MIGRATIONS = [
    (1, """
        CREATE TABLE IF NOT EXISTS events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            date TEXT NOT NULL,
            start_time TEXT DEFAULT '',
            end_time TEXT DEFAULT '',
            color TEXT DEFAULT '#4f8ef7',
            created_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL DEFAULT 'Untitled',
            content TEXT DEFAULT '',
            pinned INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now')),
            updated_at TEXT DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            notes TEXT DEFAULT '',
            priority INTEGER DEFAULT 1,
            due_date TEXT DEFAULT '',
            done INTEGER DEFAULT 0,
            created_at TEXT DEFAULT (datetime('now'))
        );
    """),
    # To add a new column in a future update, append a new tuple here, e.g.:
    # (2, "ALTER TABLE notes ADD COLUMN tags TEXT DEFAULT '';"),
]


def get_connection():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_connection() as conn:
        current_version = conn.execute("PRAGMA user_version").fetchone()[0]
        for version, sql in _MIGRATIONS:
            if version > current_version:
                conn.executescript(sql)
                conn.execute(f"PRAGMA user_version = {version}")
                current_version = version


# ── Events ──────────────────────────────────────────────────────────────────

def get_events_for_date(date_str):
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM events WHERE date = ? ORDER BY start_time", (date_str,)
        ).fetchall()


def add_event(title, description, date, start_time="", end_time="", color="#4f8ef7"):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO events (title, description, date, start_time, end_time, color) VALUES (?,?,?,?,?,?)",
            (title, description, date, start_time, end_time, color),
        )


def delete_event(event_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM events WHERE id = ?", (event_id,))


def update_event(event_id, title, description, date, start_time, end_time):
    with get_connection() as conn:
        conn.execute(
            "UPDATE events SET title=?, description=?, date=?, start_time=?, end_time=? WHERE id=?",
            (title, description, date, start_time, end_time, event_id),
        )


# ── Notes ────────────────────────────────────────────────────────────────────

def get_all_notes():
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC"
        ).fetchall()


def add_note(title="Untitled", content=""):
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, content) VALUES (?,?)", (title, content)
        )
        return cur.lastrowid


def update_note(note_id, title, content):
    with get_connection() as conn:
        conn.execute(
            "UPDATE notes SET title=?, content=?, updated_at=datetime('now') WHERE id=?",
            (title, content, note_id),
        )


def pin_note(note_id, pinned):
    with get_connection() as conn:
        conn.execute("UPDATE notes SET pinned=? WHERE id=?", (int(pinned), note_id))


def delete_note(note_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))


# ── Tasks ────────────────────────────────────────────────────────────────────

def get_all_tasks():
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM tasks ORDER BY done ASC, priority DESC, due_date ASC"
        ).fetchall()


def add_task(title, notes="", priority=1, due_date=""):
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, notes, priority, due_date) VALUES (?,?,?,?)",
            (title, notes, priority, due_date),
        )
        return cur.lastrowid


def set_task_done(task_id, done):
    with get_connection() as conn:
        conn.execute("UPDATE tasks SET done=? WHERE id=?", (int(done), task_id))


def delete_task(task_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def update_task(task_id, title, notes, priority, due_date):
    with get_connection() as conn:
        conn.execute(
            "UPDATE tasks SET title=?, notes=?, priority=?, due_date=? WHERE id=?",
            (title, notes, priority, due_date, task_id),
        )


