from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QLineEdit, QTextEdit, QSplitter,
    QSizePolicy,
)
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont

import database.db as db


class NotesView(QWidget):
    def __init__(self):
        super().__init__()
        self._current_note_id = None
        self._save_timer = QTimer()
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._auto_save)
        self._build_ui()
        self._load_notes()

    def _build_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # ── Left: note list ───────────────────────────────
        left = QWidget()
        left.setObjectName("sidebar")
        left.setMinimumWidth(220)
        left.setMaximumWidth(280)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(12, 16, 12, 8)
        notes_title = QLabel("Notes")
        notes_title.setObjectName("app_title")
        top_bar.addWidget(notes_title)
        top_bar.addStretch()
        add_btn = QPushButton("+")
        add_btn.setFixedSize(28, 28)
        add_btn.setObjectName("primary_btn")
        add_btn.setToolTip("New note")
        add_btn.clicked.connect(self._new_note)
        top_bar.addWidget(add_btn)
        left_layout.addLayout(top_bar)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search notes…")
        self._search.setContentsMargins(8, 0, 8, 0)
        self._search.textChanged.connect(self._filter_notes)
        left_layout.addWidget(self._search)
        left_layout.addSpacing(6)

        self._note_list = QListWidget()
        self._note_list.setFrameShape(QListWidget.Shape.NoFrame)
        self._note_list.currentItemChanged.connect(self._on_note_selected)
        left_layout.addWidget(self._note_list)

        del_btn = QPushButton("Delete note")
        del_btn.setObjectName("danger_btn")
        del_btn.setContentsMargins(8, 0, 8, 0)
        del_btn.clicked.connect(self._delete_note)
        left_layout.addWidget(del_btn)
        left_layout.addSpacing(8)

        splitter.addWidget(left)

        # ── Right: editor ─────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(32, 24, 32, 24)
        right_layout.setSpacing(10)

        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Note title…")
        self._title_edit.setStyleSheet(
            "font-size: 20px; font-weight: 700; background: transparent; "
            "border: none; border-bottom: 1px solid #2d2d2d; border-radius: 0; padding: 4px 0;"
        )
        self._title_edit.textChanged.connect(self._on_content_changed)
        right_layout.addWidget(self._title_edit)

        self._content_edit = QTextEdit()
        self._content_edit.setPlaceholderText("Start writing…")
        self._content_edit.setFrameShape(QTextEdit.Shape.NoFrame)
        self._content_edit.setStyleSheet(
            "font-size: 14px; line-height: 1.6; background: transparent; border: none;"
        )
        self._content_edit.textChanged.connect(self._on_content_changed)
        right_layout.addWidget(self._content_edit)

        splitter.addWidget(right)
        splitter.setSizes([250, 800])

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        # Replace direct layout with splitter
        self.layout().addWidget(splitter)

    def _load_notes(self, filter_text=""):
        self._note_list.blockSignals(True)
        self._note_list.clear()
        notes = db.get_all_notes()
        for note in notes:
            if filter_text and filter_text.lower() not in note["title"].lower():
                continue
            item = QListWidgetItem()
            item.setText(note["title"] or "Untitled")
            item.setData(Qt.ItemDataRole.UserRole, note["id"])
            if note["pinned"]:
                item.setText("📌 " + (note["title"] or "Untitled"))
            self._note_list.addItem(item)
        self._note_list.blockSignals(False)

        # re-select current note without triggering _on_note_selected (which resets the cursor)
        if self._current_note_id is not None:
            for i in range(self._note_list.count()):
                if self._note_list.item(i).data(Qt.ItemDataRole.UserRole) == self._current_note_id:
                    self._note_list.blockSignals(True)
                    self._note_list.setCurrentRow(i)
                    self._note_list.blockSignals(False)
                    break

    def _filter_notes(self, text):
        self._load_notes(filter_text=text)

    def _on_note_selected(self, current, previous):
        if not current:
            return
        note_id = current.data(Qt.ItemDataRole.UserRole)
        notes = db.get_all_notes()
        note = next((n for n in notes if n["id"] == note_id), None)
        if not note:
            return
        self._current_note_id = note_id
        self._title_edit.blockSignals(True)
        self._content_edit.blockSignals(True)
        self._title_edit.setText(note["title"])
        self._content_edit.setPlainText(note["content"])
        self._title_edit.blockSignals(False)
        self._content_edit.blockSignals(False)

    def _new_note(self):
        note_id = db.add_note("Untitled", "")
        self._current_note_id = note_id
        self._load_notes()
        self._title_edit.setFocus()
        self._title_edit.selectAll()

    def _on_content_changed(self):
        self._save_timer.start()

    def _auto_save(self):
        if self._current_note_id is None:
            return
        db.update_note(
            self._current_note_id,
            self._title_edit.text() or "Untitled",
            self._content_edit.toPlainText(),
        )
        self._load_notes(filter_text=self._search.text())

    def _delete_note(self):
        if self._current_note_id is None:
            return
        db.delete_note(self._current_note_id)
        self._current_note_id = None
        self._title_edit.clear()
        self._content_edit.clear()
        self._load_notes()
