from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QDialog, QLineEdit, QTextEdit,
    QFormLayout, QDialogButtonBox, QComboBox, QCheckBox, QSizePolicy,
)
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QColor

import database.db as db

PRIORITY_LABELS = {1: "Low", 2: "Medium", 3: "High"}
PRIORITY_COLORS = {1: "#555555", 2: "#e6a817", 3: "#e74c3c"}


class TaskDialog(QDialog):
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

        self.priority_box = QComboBox()
        for k, v in PRIORITY_LABELS.items():
            self.priority_box.addItem(v, k)
        self.priority_box.setCurrentIndex(0)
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

        if task:
            self.title_edit.setText(task["title"])
            self.notes_edit.setPlainText(task["notes"])
            idx = self.priority_box.findData(task["priority"])
            if idx >= 0:
                self.priority_box.setCurrentIndex(idx)
            self.due_edit.setText(task["due_date"])

    def get_data(self):
        return {
            "title": self.title_edit.text().strip(),
            "notes": self.notes_edit.toPlainText().strip(),
            "priority": self.priority_box.currentData(),
            "due_date": self.due_edit.text().strip(),
        }


class TaskItem(QWidget):
    def __init__(self, task, on_toggle, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(10)

        self._checkbox = QCheckBox()
        self._checkbox.setChecked(bool(task["done"]))
        self._checkbox.stateChanged.connect(lambda s: on_toggle(task["id"], bool(s)))
        layout.addWidget(self._checkbox)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)

        title_lbl = QLabel(task["title"])
        if task["done"]:
            title_lbl.setStyleSheet("color: #555555; text-decoration: line-through;")
        else:
            title_lbl.setStyleSheet("font-weight: 500; color: #d4d4d4;")
        text_col.addWidget(title_lbl)

        meta_parts = []
        if task["due_date"]:
            meta_parts.append(f"Due {task['due_date']}")
        prio_color = PRIORITY_COLORS.get(task["priority"], "#555")
        prio_lbl = PRIORITY_LABELS.get(task["priority"], "")
        meta_parts.append(prio_lbl)

        if meta_parts:
            meta = QLabel("  ·  ".join(meta_parts))
            meta.setStyleSheet(f"font-size: 11px; color: {prio_color};")
            text_col.addWidget(meta)

        layout.addLayout(text_col)
        layout.addStretch()


class TasksView(QWidget):
    def __init__(self):
        super().__init__()
        self._build_ui()
        self._load_tasks()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # ── Header ────────────────────────────────────────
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

        # ── Filter row ────────────────────────────────────
        filter_row = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter tasks…")
        self._search.textChanged.connect(self._load_tasks)
        filter_row.addWidget(self._search)

        self._show_done = QCheckBox("Show completed")
        self._show_done.setChecked(True)
        self._show_done.stateChanged.connect(self._load_tasks)
        filter_row.addWidget(self._show_done)

        layout.addLayout(filter_row)

        # ── Task list ─────────────────────────────────────
        self._task_list = QListWidget()
        self._task_list.setAlternatingRowColors(True)
        self._task_list.setSpacing(2)
        layout.addWidget(self._task_list)

        # ── Action row ────────────────────────────────────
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

    def _load_tasks(self, *_):
        self._task_list.clear()
        tasks = db.get_all_tasks()
        filter_text = self._search.text().lower()
        show_done = self._show_done.isChecked()

        for task in tasks:
            if filter_text and filter_text not in task["title"].lower():
                continue
            if not show_done and task["done"]:
                continue

            item = QListWidgetItem()
            widget = TaskItem(task, self._toggle_task)
            item.setSizeHint(widget.sizeHint())
            item.setData(Qt.ItemDataRole.UserRole, dict(task))
            self._task_list.addItem(item)
            self._task_list.setItemWidget(item, widget)

    def _toggle_task(self, task_id, done):
        db.set_task_done(task_id, done)
        self._load_tasks()

    def _add_task(self):
        dlg = TaskDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.add_task(data["title"], data["notes"], data["priority"], data["due_date"])
                self._load_tasks()

    def _edit_task(self):
        item = self._task_list.currentItem()
        if not item:
            return
        task = item.data(Qt.ItemDataRole.UserRole)
        dlg = TaskDialog(self, task)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.update_task(task["id"], data["title"], data["notes"], data["priority"], data["due_date"])
                self._load_tasks()

    def _delete_task(self):
        item = self._task_list.currentItem()
        if not item:
            return
        task = item.data(Qt.ItemDataRole.UserRole)
        db.delete_task(task["id"])
        self._load_tasks()
