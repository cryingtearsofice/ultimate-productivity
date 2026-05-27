"""
ui/tasks_view.py — Task manager page with priority levels, due dates, and completion tracking.

Layout:
    ┌─────────────────────────────────────────────────────────┐
    │  "Tasks" heading                        [+ Add Task]    │
    ├─────────────────────────────────────────────────────────┤
    │  [Filter tasks…]                [x] Show completed      │
    ├─────────────────────────────────────────────────────────┤
    │  ☐  Buy groceries          Due 2025-06-01  ·  High      │
    │  ☐  Read 10 pages                          ·  Low       │
    │  ☑  Email John             Due 2025-05-20  ·  Medium    │
    ├─────────────────────────────────────────────────────────┤
    │  [Edit]  [Delete]                                        │
    └─────────────────────────────────────────────────────────┘

PRIORITY SYSTEM
---------------
Tasks have three priority levels stored as integers in the database:
    1 = Low (grey), 2 = Medium (amber), 3 = High (red)

The list is sorted by: incomplete first → highest priority → earliest due date.
Priority colours are applied inline in TaskItem.

COMPLETION
----------
Clicking the checkbox in a TaskItem calls db.set_task_done() immediately
(no save button). The list reloads after every toggle to re-sort completed
tasks to the bottom.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QDialog, QLineEdit, QTextEdit,
    QFormLayout, QDialogButtonBox, QComboBox, QCheckBox,
)
from PySide6.QtCore import Qt

import database.db as db

# Maps the integer priority stored in the DB to a human-readable label.
PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High"}

# Colour used for the meta line (due date + priority) in each task row.
# Low = muted grey, Medium = amber warning, High = red urgent.
PRIORITY_COLORS = {1: "#555555", 2: "#e6a817", 3: "#e74c3c"}


class TaskDialog(QDialog):
    """
    Modal dialog for creating or editing a single task.

    Pass an existing task row as the 'task' argument to open in edit mode —
    fields will be pre-populated. Leave 'task' as None for a blank create form.

    Call get_data() after exec() returns Accepted to read the form values.
    """

    def __init__(self, parent=None, task=None):
        super().__init__(parent)
        self.setWindowTitle("New Task" if task is None else "Edit Task")
        self.setMinimumWidth(400)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Task title")
        form.addRow("Title:", self.title_edit)

        self.notes_edit = QTextEdit()
        self.notes_edit.setPlaceholderText("Notes (optional)")
        self.notes_edit.setMaximumHeight(70)
        form.addRow("Notes:", self.notes_edit)

        # Priority dropdown. Each item's display text is the label; the
        # associated data is the integer that maps to PRIORITY_LABELS.
        self.priority_box = QComboBox()
        for k, v in PRIORITY_LABELS.items():
            self.priority_box.addItem(v, k)  # addItem(text, userData)
        self.priority_box.setCurrentIndex(0)  # Default to Low.
        form.addRow("Priority:", self.priority_box)

        self.due_edit = QLineEdit()
        self.due_edit.setPlaceholderText("YYYY-MM-DD (optional)")
        form.addRow("Due date:", self.due_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # Pre-fill fields when editing an existing task.
        if task:
            self.title_edit.setText(task["title"])
            self.notes_edit.setPlainText(task["notes"])
            idx = self.priority_box.findData(task["priority"])
            if idx >= 0:
                self.priority_box.setCurrentIndex(idx)
            self.due_edit.setText(task["due_date"])

    def get_data(self) -> dict:
        """Return the current form values as a plain dict."""
        return {
            "title":    self.title_edit.text().strip(),
            "notes":    self.notes_edit.toPlainText().strip(),
            "priority": self.priority_box.currentData(),  # Returns the integer userData.
            "due_date": self.due_edit.text().strip(),
        }


class TaskItem(QWidget):
    """
    Custom widget rendered inside each QListWidget row.

    Shows: [checkbox]  [title]
                       [due date · priority level]

    The checkbox triggers on_toggle immediately when clicked, writing the
    done state to the database without requiring a separate save action.
    Completed tasks show their title with a strikethrough and muted colour.

    This is a display-only widget — it does not hold mutable state. The
    TasksView re-creates all TaskItem widgets from fresh DB data after any
    change, so there is no risk of stale UI state.
    """

    def __init__(self, task: dict, on_toggle, parent=None):
        """
        Args:
            task:      A dict (converted from sqlite3.Row) with all task fields.
            on_toggle: Callback(task_id: int, done: bool) called when the
                       checkbox is clicked.
        """
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        # Checkbox for marking done/undone. Uses stateChanged rather than
        # clicked so programmatic state changes also fire the callback.
        self._checkbox = QCheckBox()
        self._checkbox.setChecked(bool(task["done"]))
        self._checkbox.stateChanged.connect(lambda s: on_toggle(task["id"], bool(s)))
        layout.addWidget(self._checkbox)

        # Vertical stack: title on top, meta line (due date + priority) below.
        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        title_lbl = QLabel(task["title"])
        if task["done"]:
            # Completed tasks are visually de-emphasised with strikethrough text.
            title_lbl.setStyleSheet("color: #555555; text-decoration: line-through;")
        else:
            title_lbl.setStyleSheet("font-weight: 500; color: #d4d4d4;")
        text_col.addWidget(title_lbl)

        # Build the meta line: "Due 2025-06-01  ·  High"
        # The priority label is always shown; due date is optional.
        meta_parts = []
        if task["due_date"]:
            meta_parts.append(f"Due {task['due_date']}")
        meta_parts.append(PRIORITY_LABELS.get(task["priority"], ""))

        if meta_parts:
            meta = QLabel("  ·  ".join(meta_parts))
            prio_color = PRIORITY_COLORS.get(task["priority"], "#555")
            meta.setStyleSheet(f"font-size: 11px; color: {prio_color};")
            text_col.addWidget(meta)

        layout.addLayout(text_col)
        layout.addStretch()


class TasksView(QWidget):
    """
    The Tasks page widget.

    Manages the full list of tasks, live text filtering, a completed-tasks
    toggle, and delegates add/edit operations to TaskDialog.
    """

    def __init__(self):
        super().__init__()
        self._build_ui()
        self._load_tasks()

    def _build_ui(self) -> None:
        """Build the page layout: header, filter row, task list, action buttons."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # ── Header ────────────────────────────────────────────────────────────
        header = QHBoxLayout()
        title = QLabel("Tasks")
        title.setObjectName("page_title")
        header.addWidget(title)
        header.addStretch()
        add_btn = QPushButton("+ Add Task")
        add_btn.setObjectName("primary_btn")
        add_btn.clicked.connect(self._add_task)
        header.addWidget(add_btn)
        layout.addLayout(header)

        # ── Filter row ────────────────────────────────────────────────────────
        # Both controls call _load_tasks() when changed, which re-applies all
        # active filters on every change (simple and correct for small lists).
        filter_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter tasks…")
        self._search.textChanged.connect(self._load_tasks)
        filter_row.addWidget(self._search)

        self._show_done = QCheckBox("Show completed")
        self._show_done.setChecked(True)  # Show completed tasks by default.
        self._show_done.stateChanged.connect(self._load_tasks)
        filter_row.addWidget(self._show_done)
        layout.addLayout(filter_row)

        # ── Task list ─────────────────────────────────────────────────────────
        # Each row is a custom TaskItem widget embedded inside a QListWidgetItem.
        # setItemWidget() attaches the custom widget; setSizeHint() is required
        # so the list row is tall enough to show the two-line TaskItem layout.
        self._task_list = QListWidget()
        self._task_list.setAlternatingRowColors(True)
        self._task_list.setSpacing(2)
        layout.addWidget(self._task_list)

        # ── Action row ────────────────────────────────────────────────────────
        action_row = QHBoxLayout()
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(self._edit_task)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("danger_btn")
        del_btn.clicked.connect(self._delete_task)
        action_row.addWidget(edit_btn)
        action_row.addWidget(del_btn)
        action_row.addStretch()
        layout.addLayout(action_row)

    def _load_tasks(self, *_) -> None:
        """
        Reload the task list from the database and apply active filters.

        The *_ signature absorbs any arguments passed by Qt signals (e.g.
        QCheckBox.stateChanged passes an int) without needing separate slots.

        All tasks are fetched from SQLite sorted by done → priority → due_date,
        then filtered client-side by search text and the show-completed toggle.
        Each TaskItem is re-created fresh from the database row, so the UI
        always reflects the true database state.
        """
        self._task_list.clear()
        tasks = db.get_all_tasks()
        filter_text = self._search.text().lower()
        show_done = self._show_done.isChecked()

        for task in tasks:
            # Skip tasks that don't match the search text.
            if filter_text and filter_text not in task["title"].lower():
                continue
            # Skip completed tasks if the toggle is off.
            if not show_done and task["done"]:
                continue

            item = QListWidgetItem()
            widget = TaskItem(task, self._toggle_task)
            item.setSizeHint(widget.sizeHint())
            # Store the full task dict in the item so Edit/Delete can access
            # the id and all fields without a second database query.
            item.setData(Qt.ItemDataRole.UserRole, dict(task))
            self._task_list.addItem(item)
            self._task_list.setItemWidget(item, widget)

    def _toggle_task(self, task_id: int, done: bool) -> None:
        """
        Write the new done/undone state to the database and reload the list.
        Called by the TaskItem checkbox. Reloading re-sorts completed tasks
        to the bottom of the list automatically.
        """
        db.set_task_done(task_id, done)
        self._load_tasks()

    def _add_task(self) -> None:
        """Open a blank TaskDialog; on OK, insert the new task into the database."""
        dlg = TaskDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:  # Ignore save if the user submitted an empty title.
                db.add_task(data["title"], data["notes"], data["priority"], data["due_date"])
                self._load_tasks()

    def _edit_task(self) -> None:
        """
        Open TaskDialog pre-filled with the selected task's data.
        On OK, update the database and refresh the list. Does nothing if no
        task is selected.

        Note: editing does NOT change the 'done' state — that can only be
        changed via the checkbox to prevent accidentally un-completing a task.
        """
        item = self._task_list.currentItem()
        if not item:
            return
        task = item.data(Qt.ItemDataRole.UserRole)
        dlg = TaskDialog(self, task)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.update_task(
                    task["id"], data["title"], data["notes"],
                    data["priority"], data["due_date"]
                )
                self._load_tasks()

    def _delete_task(self) -> None:
        """
        Delete the selected task from the database immediately.
        No confirmation dialog — deletion is instant and cannot be undone.
        Does nothing if no task is selected.
        """
        item = self._task_list.currentItem()
        if not item:
            return
        task = item.data(Qt.ItemDataRole.UserRole)
        db.delete_task(task["id"])
        self._load_tasks()
