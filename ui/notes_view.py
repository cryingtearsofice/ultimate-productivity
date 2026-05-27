"""
ui/notes_view.py — Note-taking page with a sidebar list and a full editor.

Layout:
    ┌──────────────────┬──────────────────────────────────────────┐
    │  Note list       │  Title (large, borderless input)         │
    │  + search bar    │  ─────────────────────────────────────   │
    │  + new / delete  │  Body text (QTextEdit, no border)        │
    └──────────────────┴──────────────────────────────────────────┘

AUTO-SAVE BEHAVIOUR
-------------------
Notes are saved automatically. A QTimer (600 ms, single-shot) is started
every time the title or body changes. If the user keeps typing, the timer
resets each keystroke, so the database is only written 600 ms after they
pause — avoiding a write on every single character.

CURSOR-RESET BUG (fixed)
------------------------
Auto-save calls _load_notes() to refresh the sidebar list (e.g. to update
the title shown there). After repopulating the list, it must re-select the
current note so the highlight doesn't disappear. That re-selection would
normally fire currentItemChanged → _on_note_selected → setPlainText, which
resets the cursor to position 0. The fix: wrap setCurrentRow() in
blockSignals(True/False) so the signal is suppressed during the programmatic
re-selection, and the editor content is never reloaded mid-edit.
"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QLineEdit, QTextEdit, QSplitter,
)
from PySide6.QtCore import Qt, QTimer

import database.db as db


class NotesView(QWidget):
    """
    The Notes page widget.

    Key state:
      _current_note_id (int | None): The database id of the note currently
          open in the editor. None when no note is selected.
      _save_timer (QTimer): Debounce timer that triggers _auto_save() after
          the user pauses typing.
    """

    def __init__(self):
        super().__init__()
        self._current_note_id: int | None = None

        # Single-shot timer: restarted on every keystroke, fires once after
        # the user stops typing for 600 ms. This prevents writing to the
        # database on every character, which would be unnecessarily expensive.
        self._save_timer = QTimer()
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._auto_save)

        self._build_ui()
        self._load_notes()

    def _build_ui(self) -> None:
        """
        Build the two-panel splitter layout. The left panel reuses the
        "sidebar" object name so dark.qss gives it the same darker background
        as the main navigation sidebar. The QSplitter lets the user drag the
        divider to resize the panels to their preference.
        """
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(5)

        # ── Left panel: note list ─────────────────────────────────────────────
        left = QWidget()
        left.setObjectName("notes_sidebar")
        left.setMinimumWidth(180)
        left.setMaximumWidth(500)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # "Notes" heading + "+" new-note button in a horizontal bar.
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

        # Live search: filters the list as the user types (client-side, no DB query).
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search notes…")
        self._search.setContentsMargins(8, 0, 8, 0)
        self._search.textChanged.connect(self._filter_notes)
        left_layout.addWidget(self._search)
        left_layout.addSpacing(6)

        # The note list. currentItemChanged fires when the user clicks a note,
        # loading it into the right-panel editor.
        self._note_list = QListWidget()
        self._note_list.setFrameShape(QListWidget.Shape.NoFrame)
        self._note_list.currentItemChanged.connect(self._on_note_selected)
        left_layout.addWidget(self._note_list)

        # Delete button at the bottom of the sidebar. Only active when a note
        # is open (_current_note_id is not None).
        del_btn = QPushButton("Delete note")
        del_btn.setObjectName("danger_btn")
        del_btn.setContentsMargins(8, 0, 8, 0)
        del_btn.clicked.connect(self._delete_note)
        left_layout.addWidget(del_btn)
        left_layout.addSpacing(8)

        splitter.addWidget(left)

        # ── Right panel: title + body editor ─────────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(32, 24, 32, 24)
        right_layout.setSpacing(10)

        # Large title input. Styled inline to look like a heading rather than
        # a form field — no border, just a subtle bottom separator line.
        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Note title…")
        self._title_edit.setStyleSheet(
            "font-size: 20px; font-weight: 700; background: transparent; "
            "border: none; border-bottom: 1px solid #2d2d2d; border-radius: 0; padding: 4px 0;"
        )
        self._title_edit.textChanged.connect(self._on_content_changed)
        right_layout.addWidget(self._title_edit)

        # Main note body. No frame or border — it blends into the background
        # to feel like a plain writing surface.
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

        # The widget's layout was already set to main_layout above, so we
        # add the splitter to it rather than creating a new outer layout.
        self.layout().addWidget(splitter)

    def _load_notes(self, filter_text: str = "") -> None:
        """
        Repopulate the sidebar list from the database.

        If filter_text is provided, only notes whose title contains that
        string (case-insensitive) are shown. This is a client-side filter —
        all notes are fetched from SQLite and filtered in Python, which is
        fine for the note counts expected in a personal productivity app.

        After repopulating, the currently open note is re-selected so the
        sidebar highlight doesn't disappear. Signals are blocked during
        setCurrentRow() to prevent _on_note_selected from firing and
        resetting the editor cursor position mid-edit (see module docstring).
        """
        self._note_list.blockSignals(True)
        self._note_list.clear()
        notes = db.get_all_notes()
        for note in notes:
            if filter_text and filter_text.lower() not in note["title"].lower():
                continue
            item = QListWidgetItem()
            display_title = note["title"] or "Untitled"
            # Prepend a pin emoji for visually pinned notes.
            item.setText("📌 " + display_title if note["pinned"] else display_title)
            # Store the note's database id so _on_note_selected can look it up.
            item.setData(Qt.ItemDataRole.UserRole, note["id"])
            self._note_list.addItem(item)
        self._note_list.blockSignals(False)

        # Re-select the currently open note without triggering _on_note_selected.
        if self._current_note_id is not None:
            for i in range(self._note_list.count()):
                if self._note_list.item(i).data(Qt.ItemDataRole.UserRole) == self._current_note_id:
                    self._note_list.blockSignals(True)
                    self._note_list.setCurrentRow(i)
                    self._note_list.blockSignals(False)
                    break

    def _filter_notes(self, text: str) -> None:
        """Called on every keystroke in the search box to filter the note list."""
        self._load_notes(filter_text=text)

    def _on_note_selected(self, current: QListWidgetItem, previous: QListWidgetItem) -> None:
        """
        Load the selected note's content into the editor.

        Signals on both editor widgets are blocked while setting their text
        to prevent _on_content_changed from firing and starting the save timer
        — we don't want to save the old note's content over the new note.
        """
        if not current:
            return

        note_id = current.data(Qt.ItemDataRole.UserRole)

        # Fetch all notes and find the selected one. A direct-by-id query
        # would be slightly faster but get_all_notes() is negligible in cost
        # for personal-scale data and keeps the DB API surface small.
        notes = db.get_all_notes()
        note = next((n for n in notes if n["id"] == note_id), None)
        if not note:
            return

        self._current_note_id = note_id

        # Block signals so setting text doesn't trigger _on_content_changed
        # and start the auto-save timer for a note we just loaded.
        self._title_edit.blockSignals(True)
        self._content_edit.blockSignals(True)
        self._title_edit.setText(note["title"])
        self._content_edit.setPlainText(note["content"])
        self._title_edit.blockSignals(False)
        self._content_edit.blockSignals(False)

    def _new_note(self) -> None:
        """
        Create a blank note in the database, select it in the sidebar, and
        put the cursor in the title field so the user can start typing immediately.
        """
        note_id = db.add_note("Untitled", "")
        self._current_note_id = note_id
        self._load_notes()
        self._title_edit.setFocus()
        self._title_edit.selectAll()  # Select "Untitled" so the first keystroke replaces it.

    def _on_content_changed(self) -> None:
        """
        Restart the debounce timer on every change to the title or body.
        The timer will fire _auto_save() 600 ms after the user stops typing.
        Restarting (not just starting) ensures rapid typing doesn't queue
        multiple saves — there is always exactly one pending save at a time.
        """
        self._save_timer.start()

    def _auto_save(self) -> None:
        """
        Write the current editor contents to the database.
        Called automatically by _save_timer — never called directly by the user.

        After saving, _load_notes() is called to refresh the sidebar in case
        the title changed. The cursor position is preserved because
        _load_notes() blocks signals during re-selection (see _load_notes).
        """
        if self._current_note_id is None:
            return
        db.update_note(
            self._current_note_id,
            self._title_edit.text() or "Untitled",  # Never save a blank title.
            self._content_edit.toPlainText(),
        )
        # Refresh the sidebar to show the updated title, respecting any active search filter.
        self._load_notes(filter_text=self._search.text())

    def _delete_note(self) -> None:
        """
        Delete the currently open note from the database and clear the editor.
        This action is immediate and cannot be undone — there is no confirmation
        dialog, so use with care. The editor is cleared to avoid showing stale
        content that no longer exists in the database.
        """
        if self._current_note_id is None:
            return
        db.delete_note(self._current_note_id)
        self._current_note_id = None
        self._title_edit.clear()
        self._content_edit.clear()
        self._load_notes()
