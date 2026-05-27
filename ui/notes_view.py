"""
ui/notes_view.py — Note-taking page with Markdown editor and live preview.

Layout:
    ┌──────────────────┬──────────────────────────────────────────────────────┐
    │  Note list       │  [toolbar: ········· Preview toggle]                 │
    │  + search bar    ├──────────────────────┬───────────────────────────────┤
    │  + new / delete  │  Title               │  Rendered HTML preview        │
    │                  │  ─────────────────   │  (shown when Preview toggled) │
    │                  │  Body (Markdown)     │                               │
    └──────────────────┴──────────────────────┴───────────────────────────────┘

MARKDOWN SUPPORT
----------------
The content editor has live syntax highlighting via MarkdownHighlighter, which
colours headings, bold, italic, strikethrough, highlight, code, task lists,
links, wiki links, tables, footnotes, and comments as the user types.

The Preview button (top-right of the editor area) renders the note to HTML using
the 'markdown' Python library and shows it in a side-by-side read-only pane.
The preview refreshes automatically whenever the auto-save timer fires.

Obsidian-specific syntax handled in the preview renderer (_render_markdown):
  ==highlight==    →  <mark> tags
  [[wiki links]]   →  styled <span> elements
  %%comments%%     →  removed from output
  - [ ] / - [x]   →  HTML checkboxes

AUTO-SAVE BEHAVIOUR
-------------------
A QTimer (600 ms, single-shot) fires _auto_save() after the user pauses typing.
The editor state (cursor position, scroll) is preserved because _load_notes()
blocks signals during the programmatic sidebar re-selection (see _load_notes).
"""

import re
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QListWidget, QListWidgetItem, QLineEdit, QTextEdit, QSplitter,
)
from PySide6.QtCore import Qt, QTimer

import database.db as db
from ui.markdown_highlighter import MarkdownHighlighter

# Try to import the markdown library. If not installed, the preview pane shows
# a helpful install message instead of crashing.
try:
    import markdown as _md_lib
    _MARKDOWN_AVAILABLE = True
except ImportError:
    _MARKDOWN_AVAILABLE = False


# ── Preview HTML template ─────────────────────────────────────────────────────
# Dark-themed CSS injected into every rendered preview so colours match the app.
# This is embedded directly in the HTML so no external stylesheet is needed.
_PREVIEW_CSS = """
<style>
  body {
    background: #1e1e1e;
    color: #d4d4d4;
    font-family: 'Segoe UI', sans-serif;
    font-size: 14px;
    line-height: 1.7;
    padding: 24px 32px;
    margin: 0;
  }
  h1 { color: #569cd6; font-size: 2em;   border-bottom: 1px solid #2d2d2d; padding-bottom: 6px; }
  h2 { color: #4ec9b0; font-size: 1.5em; border-bottom: 1px solid #2d2d2d; padding-bottom: 4px; }
  h3 { color: #9cdcfe; font-size: 1.25em; }
  h4 { color: #ce9178; font-size: 1.1em; }
  h5, h6 { color: #dcdcaa; }
  strong { color: #ffffff; }
  del    { color: #858585; }
  mark   { background: #ffd700; color: #1e1e1e; padding: 0 2px; border-radius: 2px; }
  code {
    background: #252526;
    color: #ce9178;
    padding: 1px 6px;
    border-radius: 3px;
    font-family: 'Consolas', monospace;
    font-size: 13px;
  }
  pre {
    background: #252526;
    border: 1px solid #3a3a3a;
    border-radius: 6px;
    padding: 12px 16px;
    overflow-x: auto;
  }
  pre code { background: none; padding: 0; }
  blockquote {
    border-left: 3px solid #4f8ef7;
    margin: 8px 0;
    padding: 4px 16px;
    color: #888;
    background: #252526;
    border-radius: 0 4px 4px 0;
  }
  a { color: #4f8ef7; text-decoration: none; }
  a:hover { text-decoration: underline; }
  table { border-collapse: collapse; width: 100%; margin: 8px 0; }
  th { background: #252526; color: #d4d4d4; padding: 8px 12px; border: 1px solid #3a3a3a; text-align: left; }
  td { padding: 6px 12px; border: 1px solid #3a3a3a; }
  tr:nth-child(even) { background: #252526; }
  hr  { border: none; border-top: 1px solid #3a3a3a; margin: 16px 0; }
  input[type="checkbox"] { margin-right: 6px; }
  .wikilink { color: #c586c0; cursor: pointer; }
  sup { color: #c586c0; font-size: 0.8em; }
</style>
"""


def _render_markdown(text: str) -> str:
    """
    Convert a Markdown string to a styled HTML document for the preview pane.

    Preprocessing steps (applied before the standard markdown parser):
      1. Strip Obsidian comments (%%...%%) — they should be invisible in preview.
      2. Convert ==highlight== to <mark>highlight</mark> (not in CommonMark).
      3. Convert [[wiki|alias]] and [[wiki]] to <span class="wikilink"> elements.
      4. Convert task list items (- [ ] / - [x]) to HTML checkboxes because the
         'markdown' library does not handle this syntax natively.

    The 'extra' extension bundle adds: tables, fenced code blocks, footnotes,
    definition lists, attribute lists, and abbreviations.
    'nl2br' converts single newlines to <br> (matches Obsidian behaviour).
    'sane_lists' prevents a numbered list from interrupting a paragraph.
    """
    if not _MARKDOWN_AVAILABLE:
        return (
            _PREVIEW_CSS
            + "<p style='color:#888'>Install the <code>markdown</code> package "
            + "to enable preview:<br><code>pip install markdown</code></p>"
        )

    # 1. Remove Obsidian comments %%...%% (including multi-line ones).
    text = re.sub(r"%%.*?%%", "", text, flags=re.DOTALL)

    # 2. Convert ==highlight== → <mark>highlight</mark>.
    text = re.sub(r"==([^=\n]+)==", r"<mark>\1</mark>", text)

    # 3. Convert wiki links: [[page|alias]] first, then [[page]].
    #    The alias variant must come first so the | is consumed before the
    #    simpler pattern matches.
    text = re.sub(
        r"\[\[([^\]|]+)\|([^\]]+)\]\]",
        r'<span class="wikilink">\2</span>',
        text,
    )
    text = re.sub(
        r"\[\[([^\]]+)\]\]",
        r'<span class="wikilink">\1</span>',
        text,
    )

    # 4. Convert task list items to HTML checkboxes.
    #    The list marker itself is kept so the markdown parser still makes a <li>.
    text = re.sub(
        r"^(\s*)[-*+] \[ \] ",
        r"\1- <input type='checkbox' disabled> ",
        text, flags=re.MULTILINE,
    )
    text = re.sub(
        r"^(\s*)[-*+] \[[xX]\] ",
        r"\1- <input type='checkbox' checked disabled> ",
        text, flags=re.MULTILINE,
    )

    body = _md_lib.markdown(text, extensions=[
        "extra",       # tables, fenced code, footnotes, definition lists, etc.
        "nl2br",       # single newlines → <br> (Obsidian-style)
        "sane_lists",  # prevents numbered lists from hijacking paragraphs
        "toc",         # [TOC] macro support
    ])

    return _PREVIEW_CSS + body


# ── Main view widget ──────────────────────────────────────────────────────────

class NotesView(QWidget):
    """
    The Notes page widget.

    Key state:
      _current_note_id (int | None): Database id of the note open in the editor.
          None when no note is selected.
      _save_timer (QTimer): Debounce timer — fires _auto_save() 600 ms after
          the user stops typing.
      _highlighter (MarkdownHighlighter): Attached to the content editor's
          document. Provides live Markdown syntax colouring.
    """

    def __init__(self):
        super().__init__()
        self._current_note_id: int | None = None

        # Debounce timer: restarted on every keystroke, fires once after 600 ms
        # of inactivity. Prevents a database write on every single character.
        self._save_timer = QTimer()
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(600)
        self._save_timer.timeout.connect(self._auto_save)

        self._build_ui()
        self._load_notes()

    def _build_ui(self) -> None:
        """
        Construct the three-region layout:
          - Left QSplitter panel: the note list sidebar.
          - Right panel: toolbar row + an inner horizontal QSplitter that holds
            the Markdown editor (always visible) and the HTML preview (toggleable).
        """
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Outer splitter: note list | editor+preview
        outer_splitter = QSplitter(Qt.Orientation.Horizontal)
        outer_splitter.setChildrenCollapsible(False)
        outer_splitter.setHandleWidth(5)

        # ── Left panel: note list ─────────────────────────────────────────────
        # Uses a distinct objectName ("notes_sidebar") so dark.qss can style
        # it with the same dark background as the main nav sidebar but without
        # the fixed min/max-width that would block the splitter from resizing.
        left = QWidget()
        left.setObjectName("notes_sidebar")
        left.setMinimumWidth(180)
        left.setMaximumWidth(500)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # "Notes" heading + "+" new-note button.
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

        # Live search field — filters sidebar as the user types (no DB query).
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search notes…")
        self._search.setContentsMargins(8, 0, 8, 0)
        self._search.textChanged.connect(self._filter_notes)
        left_layout.addWidget(self._search)
        left_layout.addSpacing(6)

        # Note list — currentItemChanged loads the selected note into the editor.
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

        outer_splitter.addWidget(left)

        # ── Right panel: toolbar + editor/preview ─────────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)

        # Toolbar — sits above the editor, contains the Preview toggle button.
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(32, 10, 16, 6)
        toolbar.addStretch()

        self._preview_btn = QPushButton("Preview")
        self._preview_btn.setCheckable(True)  # Stays pressed when active.
        self._preview_btn.setFixedHeight(26)
        self._preview_btn.setToolTip("Toggle rendered Markdown preview")
        self._preview_btn.toggled.connect(self._toggle_preview)
        toolbar.addWidget(self._preview_btn)
        right_layout.addLayout(toolbar)

        # Inner splitter: Markdown editor | HTML preview
        # The preview side is hidden at startup; _toggle_preview() shows it.
        self._inner_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._inner_splitter.setChildrenCollapsible(False)
        self._inner_splitter.setHandleWidth(5)

        # Editor pane (title + Markdown body with syntax highlighting).
        editor_pane = QWidget()
        editor_layout = QVBoxLayout(editor_pane)
        editor_layout.setContentsMargins(32, 4, 32, 24)
        editor_layout.setSpacing(10)

        self._title_edit = QLineEdit()
        self._title_edit.setPlaceholderText("Note title…")
        self._title_edit.setStyleSheet(
            "font-size: 20px; font-weight: 700; background: transparent; "
            "border: none; border-bottom: 1px solid #2d2d2d; "
            "border-radius: 0; padding: 4px 0;"
        )
        self._title_edit.textChanged.connect(self._on_content_changed)
        editor_layout.addWidget(self._title_edit)

        self._content_edit = QTextEdit()
        self._content_edit.setPlaceholderText(
            "Start writing…\n\n"
            "# Heading   **bold**   *italic*   ==highlight==\n"
            "- [ ] task   [[wiki link]]   `code`"
        )
        self._content_edit.setFrameShape(QTextEdit.Shape.NoFrame)
        self._content_edit.setStyleSheet(
            "font-size: 13px; background: transparent; border: none; "
            "font-family: 'Inter', 'Segoe UI', sans-serif;"
        )
        self._content_edit.textChanged.connect(self._on_content_changed)
        editor_layout.addWidget(self._content_edit)

        # Attach the Markdown syntax highlighter to the editor document.
        # MarkdownHighlighter hooks into QTextDocument and is called automatically
        # by Qt whenever the document changes — no manual wiring needed.
        self._highlighter = MarkdownHighlighter(self._content_edit.document())

        # Inform the highlighter every time the cursor moves so it can reveal
        # syntax markers for the element under the cursor and hide all others.
        # This drives the Obsidian-style "live preview" marker show/hide behaviour.
        self._content_edit.cursorPositionChanged.connect(self._on_cursor_moved)

        self._inner_splitter.addWidget(editor_pane)

        # Preview pane — read-only QTextEdit that displays rendered HTML.
        # Hidden by default; shown when the Preview button is toggled on.
        self._preview_pane = QTextEdit()
        self._preview_pane.setReadOnly(True)
        self._preview_pane.setFrameShape(QTextEdit.Shape.NoFrame)
        self._preview_pane.setStyleSheet("border-left: 1px solid #2d2d2d;")
        self._preview_pane.hide()
        self._inner_splitter.addWidget(self._preview_pane)

        right_layout.addWidget(self._inner_splitter)

        outer_splitter.addWidget(right)
        outer_splitter.setSizes([250, 800])

        # The widget's layout was set to main_layout via QHBoxLayout(self) above.
        self.layout().addWidget(outer_splitter)

    # ── Preview toggle ────────────────────────────────────────────────────────

    def _toggle_preview(self, visible: bool) -> None:
        """
        Show or hide the rendered Markdown preview pane.

        When shown: splits the inner area 50/50 between editor and preview,
        then immediately renders the current note content.
        When hidden: collapses the preview pane so the editor uses full width.

        Args:
            visible: True when the Preview button is toggled on.
        """
        if visible:
            self._preview_pane.show()
            total = self._inner_splitter.width()
            self._inner_splitter.setSizes([total // 2, total // 2])
            self._update_preview()
        else:
            self._preview_pane.hide()

    def _on_cursor_moved(self) -> None:
        """
        Forward the current cursor position to the highlighter on every move.

        The highlighter uses the block number and character offset to decide
        which syntax markers to reveal (cursor inside that span) versus hide
        (cursor elsewhere). Only the two affected blocks are rehighlighted,
        keeping the cost proportional to a single line rather than the whole doc.
        """
        cursor = self._content_edit.textCursor()
        self._highlighter.update_cursor(cursor.blockNumber(), cursor.positionInBlock())

    def _update_preview(self) -> None:
        """
        Re-render the note body as HTML and push it into the preview pane.

        Only runs when the preview is visible — skipped otherwise to avoid
        unnecessary markdown parsing on every auto-save when preview is closed.
        """
        if not self._preview_pane.isVisible():
            return
        raw = self._content_edit.toPlainText()
        self._preview_pane.setHtml(_render_markdown(raw))

    # ── Note list management ──────────────────────────────────────────────────

    def _load_notes(self, filter_text: str = "") -> None:
        """
        Repopulate the sidebar list from the database.

        If filter_text is set, only notes whose title contains that string
        (case-insensitive) are shown — all filtering happens in Python since
        personal note counts are small enough to make a full fetch negligible.

        After repopulating, the currently open note is re-selected using
        blockSignals() to prevent _on_note_selected from firing, which would
        reload the editor text and reset the cursor position mid-edit.
        """
        self._note_list.blockSignals(True)
        self._note_list.clear()

        notes = db.get_all_notes()
        for note in notes:
            if filter_text and filter_text.lower() not in note["title"].lower():
                continue
            display = note["title"] or "Untitled"
            item = QListWidgetItem("📌 " + display if note["pinned"] else display)
            # Store the id so _on_note_selected can look up the full row.
            item.setData(Qt.ItemDataRole.UserRole, note["id"])
            self._note_list.addItem(item)

        self._note_list.blockSignals(False)

        # Re-select the open note without triggering _on_note_selected.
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
        Load the selected note's title and content into the editor.

        Signals on both editor fields are blocked while setting text to prevent
        _on_content_changed from firing (which would start the auto-save timer
        for a note we just loaded, not one the user is actively editing).
        """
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
        # Reset cursor tracking so the upcoming setPlainText() highlightBlock()
        # pass hides all markers instead of revealing them at the old note's
        # cursor position.
        self._highlighter.reset_cursor()
        self._content_edit.setPlainText(note["content"])
        self._title_edit.blockSignals(False)
        self._content_edit.blockSignals(False)

        # Refresh the preview immediately when switching notes (if visible).
        self._update_preview()

    def _new_note(self) -> None:
        """
        Create a blank note in the database, select it, and focus the title
        field with 'Untitled' pre-selected so the first keystroke replaces it.
        """
        note_id = db.add_note("Untitled", "")
        self._current_note_id = note_id
        self._load_notes()
        self._title_edit.setFocus()
        self._title_edit.selectAll()

    # ── Auto-save ─────────────────────────────────────────────────────────────

    def _on_content_changed(self) -> None:
        """
        Restart the debounce timer on every title or body change.
        The timer fires _auto_save() once, 600 ms after the user pauses typing.
        Restarting (not just starting) ensures rapid typing queues only one save.
        """
        self._save_timer.start()

    def _auto_save(self) -> None:
        """
        Write the current editor contents to the database and refresh the sidebar.

        Also updates the preview pane if it is currently visible, so the rendered
        output stays in sync with what the user just finished typing.

        The cursor position is preserved because _load_notes() blocks signals
        when re-selecting the current row (see _load_notes docstring).
        """
        if self._current_note_id is None:
            return

        db.update_note(
            self._current_note_id,
            self._title_edit.text() or "Untitled",
            self._content_edit.toPlainText(),
        )

        # Refresh the sidebar title in case the user renamed the note.
        self._load_notes(filter_text=self._search.text())

        # Re-render the preview to reflect the latest content.
        self._update_preview()

    def _delete_note(self) -> None:
        """
        Permanently delete the open note from the database and clear the editor.
        Immediate and irreversible — no confirmation dialog.
        """
        if self._current_note_id is None:
            return
        db.delete_note(self._current_note_id)
        self._current_note_id = None
        self._title_edit.clear()
        self._content_edit.clear()
        self._load_notes()
