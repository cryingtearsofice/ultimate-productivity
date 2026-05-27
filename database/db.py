"""
database/db.py — SQLite persistence layer for Prodify.

All reads and writes to the database go through this file. The rest of the
application never imports sqlite3 directly — it only calls the functions
defined here. This keeps the database logic in one place and makes it easy
to swap the storage backend in the future without touching UI code.

DATABASE LOCATION
-----------------
The database is stored at:
    ~/.prodapp/data.db   (e.g. C:/Users/YourName/.prodapp/data.db on Windows)

The .prodapp folder is created automatically on first run if it does not
already exist.

SCHEMA VERSIONING & MIGRATIONS
-------------------------------
The database uses SQLite's built-in PRAGMA user_version to track which
version of the schema is currently applied. On every app startup, init_db()
compares that version number against the _MIGRATIONS list and applies any
entries that haven't been run yet — in order.

Rules for adding new migrations:
  - APPEND a new (version, sql) tuple to _MIGRATIONS. Never edit or remove
    existing entries, because existing user databases have already applied
    those and rely on their state.
  - Use ALTER TABLE ... ADD COLUMN for adding columns (safe on existing data).
  - Never DROP or RENAME columns; SQLite has limited ALTER TABLE support and
    it would destroy user data.
  - Each migration's SQL is run inside executescript(), which is
    auto-committed by sqlite3, so each migration is atomic.

Example of a future migration:
    (2, "ALTER TABLE notes ADD COLUMN tags TEXT DEFAULT '';"),
"""

import sqlite3
from pathlib import Path

# Where the database file lives on disk. Using Path.home() means it works
# on any OS without hardcoding a path (Windows, macOS, Linux).
DB_PATH = Path.home() / ".prodapp" / "data.db"

# ── Schema migrations ─────────────────────────────────────────────────────────
#
# Each tuple is (schema_version: int, sql: str).
# init_db() applies only the migrations whose version number is higher than
# the current PRAGMA user_version stored in the database file.
#
# TO ADD A NEW FEATURE THAT REQUIRES A DATABASE CHANGE:
#   1. Append a new tuple with the next version number.
#   2. Write only the SQL needed for that change (ALTER TABLE, CREATE TABLE, etc.).
#   3. Do NOT touch any existing tuple — existing users would skip it because
#      their user_version is already past it.
_MIGRATIONS = [
    (1, """
        CREATE TABLE IF NOT EXISTS events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            title       TEXT    NOT NULL,
            description TEXT    DEFAULT '',
            date        TEXT    NOT NULL,        -- stored as ISO-8601: YYYY-MM-DD
            start_time  TEXT    DEFAULT '',      -- stored as HH:MM (24-hour), optional
            end_time    TEXT    DEFAULT '',      -- stored as HH:MM (24-hour), optional
            color       TEXT    DEFAULT '#4f8ef7',
            created_at  TEXT    DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS notes (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            title      TEXT    NOT NULL DEFAULT 'Untitled',
            content    TEXT    DEFAULT '',
            pinned     INTEGER DEFAULT 0,        -- 0 = not pinned, 1 = pinned (shown at top)
            created_at TEXT    DEFAULT (datetime('now')),
            updated_at TEXT    DEFAULT (datetime('now'))  -- updated on every save
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            title      TEXT    NOT NULL,
            notes      TEXT    DEFAULT '',
            priority   INTEGER DEFAULT 1,        -- 1 = Low, 2 = Medium, 3 = High
            due_date   TEXT    DEFAULT '',       -- ISO-8601 date string, optional
            done       INTEGER DEFAULT 0,        -- 0 = incomplete, 1 = complete
            created_at TEXT    DEFAULT (datetime('now'))
        );
    """),
    # ── Future migrations go below this line ──────────────────────────────────
    # (2, "ALTER TABLE notes ADD COLUMN tags TEXT DEFAULT '';"),
]


# ── Connection helper ─────────────────────────────────────────────────────────

def get_connection() -> sqlite3.Connection:
    """
    Open and return a connection to the SQLite database.

    - Creates the ~/.prodapp directory if it doesn't exist yet.
    - Sets row_factory = sqlite3.Row so query results can be accessed by
      column name (e.g. row["title"]) instead of only by index.
    - Enables foreign key enforcement, which SQLite disables by default.
      This ensures ON DELETE CASCADE rules on habit_logs work correctly
      if habits are re-added in the future.

    Every function in this module calls get_connection() inside a 'with'
    block, which automatically commits on success or rolls back on error.
    """
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ── Initialisation ────────────────────────────────────────────────────────────

def init_db() -> None:
    """
    Run any pending schema migrations and bring the database up to date.

    Called once at application startup (in main.py) before any UI is shown.
    Safe to call multiple times — migrations are skipped if already applied.

    How it works:
      1. Read PRAGMA user_version from the database file (0 for a brand-new file).
      2. Walk through _MIGRATIONS in order.
      3. For each migration whose version number is greater than the current
         version, execute its SQL and update user_version.
      4. Stop when all migrations have been applied.

    This means a user who installed the app at v1 and upgrades to v3 will
    automatically receive migrations 2 and 3 on their next launch, without
    losing any data.
    """
    with get_connection() as conn:
        current_version = conn.execute("PRAGMA user_version").fetchone()[0]
        for version, sql in _MIGRATIONS:
            if version > current_version:
                conn.executescript(sql)
                # user_version must be set with a direct string substitution
                # because PRAGMA does not support parameterised queries (?).
                # The value is always a trusted integer from _MIGRATIONS, so
                # there is no injection risk here.
                conn.execute(f"PRAGMA user_version = {version}")
                current_version = version


# ── Events ────────────────────────────────────────────────────────────────────

def get_events_for_date(date_str: str):
    """
    Return all events scheduled on a specific date, ordered by start time.

    Args:
        date_str: ISO-8601 date string (YYYY-MM-DD), e.g. "2025-05-27".

    Returns:
        A list of sqlite3.Row objects. Access fields by name, e.g. row["title"].
    """
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM events WHERE date = ? ORDER BY start_time",
            (date_str,)
        ).fetchall()


def add_event(title: str, description: str, date: str,
              start_time: str = "", end_time: str = "", color: str = "#4f8ef7") -> None:
    """
    Insert a new calendar event into the database.

    Args:
        title:       Display name of the event (required).
        description: Optional longer description shown in the detail view.
        date:        ISO-8601 date string (YYYY-MM-DD) the event falls on.
        start_time:  Optional start time as "HH:MM" (24-hour clock).
        end_time:    Optional end time as "HH:MM" (24-hour clock).
        color:       Hex colour string used to tint the event in the UI.
    """
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO events (title, description, date, start_time, end_time, color) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (title, description, date, start_time, end_time, color),
        )


def delete_event(event_id: int) -> None:
    """Permanently remove an event by its primary key."""
    with get_connection() as conn:
        conn.execute("DELETE FROM events WHERE id = ?", (event_id,))


def update_event(event_id: int, title: str, description: str,
                 date: str, start_time: str, end_time: str) -> None:
    """
    Overwrite the editable fields of an existing event.

    The event's color and created_at are intentionally not updated here —
    color changes are not yet exposed in the UI, and created_at should
    always reflect when the event was first made.
    """
    with get_connection() as conn:
        conn.execute(
            "UPDATE events SET title=?, description=?, date=?, start_time=?, end_time=? "
            "WHERE id=?",
            (title, description, date, start_time, end_time, event_id),
        )


# ── Notes ─────────────────────────────────────────────────────────────────────

def get_all_notes():
    """
    Return every note, sorted so pinned notes appear first, then by most
    recently updated. This is the order displayed in the notes sidebar.

    Returns:
        A list of sqlite3.Row objects with all columns from the notes table.
    """
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM notes ORDER BY pinned DESC, updated_at DESC"
        ).fetchall()


def add_note(title: str = "Untitled", content: str = "") -> int:
    """
    Create a new blank note and return its new id.

    The id is returned so the caller (NotesView) can immediately select
    the new note in the sidebar without needing a second query.
    """
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO notes (title, content) VALUES (?, ?)",
            (title, content)
        )
        return cur.lastrowid


def update_note(note_id: int, title: str, content: str) -> None:
    """
    Save the latest title and content for a note and refresh updated_at.

    Called automatically by NotesView's auto-save timer (600 ms after the
    user stops typing), so the user never needs to press a save button.
    updated_at is always set to the current UTC time so the sort order in
    get_all_notes() reflects recent activity.
    """
    with get_connection() as conn:
        conn.execute(
            "UPDATE notes SET title=?, content=?, updated_at=datetime('now') WHERE id=?",
            (title, content, note_id),
        )


def pin_note(note_id: int, pinned: bool) -> None:
    """
    Toggle the pinned flag on a note.

    Pinned notes are sorted to the top of the sidebar list regardless of
    when they were last edited. Stored as an integer (1/0) because SQLite
    has no native boolean type.
    """
    with get_connection() as conn:
        conn.execute("UPDATE notes SET pinned=? WHERE id=?", (int(pinned), note_id))


def delete_note(note_id: int) -> None:
    """Permanently delete a note by its primary key. This cannot be undone."""
    with get_connection() as conn:
        conn.execute("DELETE FROM notes WHERE id = ?", (note_id,))


# ── Tasks ─────────────────────────────────────────────────────────────────────

def get_all_tasks():
    """
    Return all tasks sorted by:
      1. Incomplete tasks first (done = 0 sorts before done = 1).
      2. Highest priority first within each group (3 > 2 > 1).
      3. Earliest due date first among tasks with the same priority.
         Empty due_date strings sort last because '' < any date string.

    Returns:
        A list of sqlite3.Row objects with all columns from the tasks table.
    """
    with get_connection() as conn:
        return conn.execute(
            "SELECT * FROM tasks ORDER BY done ASC, priority DESC, due_date ASC"
        ).fetchall()


def add_task(title: str, notes: str = "", priority: int = 1, due_date: str = "") -> int:
    """
    Insert a new task and return its new id.

    Args:
        title:    Short description of the task (required).
        notes:    Optional longer notes or context for the task.
        priority: 1 = Low, 2 = Medium, 3 = High. Defaults to Low.
        due_date: Optional ISO-8601 date string (YYYY-MM-DD).

    Returns:
        The integer primary key of the newly created task row.
    """
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO tasks (title, notes, priority, due_date) VALUES (?, ?, ?, ?)",
            (title, notes, priority, due_date),
        )
        return cur.lastrowid


def set_task_done(task_id: int, done: bool) -> None:
    """
    Mark a task as complete or incomplete.

    Stored as an integer (1/0) rather than a boolean because SQLite has no
    native boolean type. The UI checkbox calls this immediately when toggled,
    so changes take effect without an explicit save action.
    """
    with get_connection() as conn:
        conn.execute("UPDATE tasks SET done=? WHERE id=?", (int(done), task_id))


def delete_task(task_id: int) -> None:
    """Permanently remove a task by its primary key. This cannot be undone."""
    with get_connection() as conn:
        conn.execute("DELETE FROM tasks WHERE id = ?", (task_id,))


def update_task(task_id: int, title: str, notes: str, priority: int, due_date: str) -> None:
    """
    Overwrite the editable fields of an existing task.

    The 'done' field is intentionally excluded — completion state is only
    changed via set_task_done() to prevent accidental resets when editing.
    """
    with get_connection() as conn:
        conn.execute(
            "UPDATE tasks SET title=?, notes=?, priority=?, due_date=? WHERE id=?",
            (title, notes, priority, due_date, task_id),
        )
