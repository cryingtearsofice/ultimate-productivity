"""
ui/markdown_highlighter.py — Live syntax highlighter for Obsidian-compatible Markdown.

Applied to the notes editor QTextEdit so the user gets coloured syntax feedback
while writing in raw Markdown, similar to Obsidian's Source Mode.

MARKER HIDE / SHOW (Obsidian Live Preview behaviour)
-----------------------------------------------------
Syntax markers (like ** for bold, # for headings) are hidden — their foreground
colour is set to #1e1e1e, the same colour as the parent widget background —
when the text cursor is NOT within the formatted span. When the cursor moves
inside the span, the markers reappear so the user can see and edit the raw
Markdown syntax. This mimics Obsidian's "Live Preview" mode.

Two rule lists drive this:

  _inline_rules  — tuples of (pattern, full_match_fmt, marker_group_indices)
      pattern             : QRegularExpression with capture groups.
      full_match_fmt      : Applied to the entire match (group 0).
      marker_group_indices: Capture-group numbers whose text is hidden when the
                            cursor is outside the match. Empty list = no hiding.

  _block_rules — tuples of (pattern, fmt)
      Applied without any cursor-dependent hiding. Used for elements where
      marker hiding is not practical (inline code / highlight both have a
      coloured background behind their delimiters, so hiding the foreground
      alone leaves a visible background strip).

SUPPORTED SYNTAX
----------------
Inline rules (markers hidden when cursor elsewhere):
  Headings          # H1  ## H2  ### H3 … ###### H6   — # prefix hidden
  Bold              **text**  __text__                 — ** / __ hidden
  Italic            *text*  _text_                     — * / _ hidden
  Bold + italic     ***text***  ___text___             — *** / ___ hidden
  Strikethrough     ~~text~~                           — ~~ hidden
  Blockquote        > text                             — > hidden
  Markdown link     [label](url)                       — [ and ](url) hidden
  Wiki link         [[page]]  [[page|alias]]           — [[ and ]] hidden

Block rules (markers always visible):
  Highlight         ==text==          (Obsidian-specific)
  Inline code       `code`
  Task — open       - [ ] todo
  Task — done       - [x] done
  Unordered list    - item  * item  + item
  Ordered list      1. item
  Horizontal rule   ---  ***  ___
  Tables            | col | col |
  Footnotes         [^label]
  Comments          %%hidden text%%   (Obsidian-specific)
  Escape            \\*  \\_  etc.

Multi-line:
  Fenced code       ``` lang … ```  or  ~~~ … ~~~
      Tracked with Qt block state (STATE_NORMAL=0, STATE_CODE_BLOCK=1).
      Lines inside a fence are styled uniformly and skip all other rules.

This highlighter is read-only — it never modifies the document text.
Actual Markdown→HTML rendering for the preview pane is done separately in
notes_view.py using the 'markdown' Python library.
"""

from PySide6.QtGui import QSyntaxHighlighter, QTextCharFormat, QFont, QColor
from PySide6.QtCore import QRegularExpression


class MarkdownHighlighter(QSyntaxHighlighter):
    """
    QSyntaxHighlighter subclass for Markdown text with cursor-aware marker hiding.

    Qt calls highlightBlock() for every visible line whenever the document
    changes. Rules are split into two lists:

      _inline_rules  — (pattern, fmt, marker_groups): full match gets fmt;
                        marker groups get _hidden_fmt when cursor is elsewhere.
      _block_rules   — (pattern, fmt): applied as-is, no hiding.

    Multi-line fenced code blocks use Qt's block-state mechanism:
        STATE_NORMAL     = 0  (default)
        STATE_CODE_BLOCK = 1  (inside a ``` or ~~~ fence)
    """

    STATE_NORMAL = 0
    STATE_CODE_BLOCK = 1

    # Foreground colour used to hide syntax markers.
    # Must match the parent widget background so hidden text is invisible.
    # The editor uses background: transparent; its visible background comes
    # from the parent QWidget which gets #1e1e1e from dark.qss.
    _HIDDEN_FG = "#1e1e1e"

    def __init__(self, document):
        super().__init__(document)

        # (QRegularExpression, QTextCharFormat, list[int])
        self._inline_rules: list[tuple[QRegularExpression, QTextCharFormat, list[int]]] = []
        # (QRegularExpression, QTextCharFormat)
        self._block_rules: list[tuple[QRegularExpression, QTextCharFormat]] = []

        self._hidden_fmt: QTextCharFormat = None
        self._code_block_fmt: QTextCharFormat = None
        self._code_fence_fmt: QTextCharFormat = None

        # Cursor position tracked by update_cursor(), called from NotesView.
        # -1 means position unknown — all markers default to hidden.
        self._cursor_block: int = -1
        self._cursor_pos_in_block: int = -1

        self._build_rules()

    # ── Cursor tracking ────────────────────────────────────────────────────────

    def update_cursor(self, block_number: int, pos_in_block: int) -> None:
        """
        Notify the highlighter that the editor cursor has moved.

        Called by NotesView on every cursorPositionChanged signal. Triggers
        targeted rehighlighting of only the affected blocks:
          - The block the cursor LEFT   → markers in that block get hidden again.
          - The block the cursor ENTERED or moved within → markers at the new
            cursor position are revealed; others on the same line are hidden.

        Rehighlighting at most two blocks per cursor move keeps the cost low
        even in large notes.

        Args:
            block_number : QTextCursor.blockNumber() — 0-indexed line number.
            pos_in_block : QTextCursor.positionInBlock() — character offset.
        """
        old_block = self._cursor_block
        old_pos   = self._cursor_pos_in_block

        if block_number == old_block and pos_in_block == old_pos:
            return   # cursor did not actually move

        self._cursor_block        = block_number
        self._cursor_pos_in_block = pos_in_block

        doc = self.document()
        if not doc:
            return

        # Re-hide markers in the block we just left.
        if old_block >= 0 and old_block != block_number:
            blk = doc.findBlockByNumber(old_block)
            if blk.isValid():
                self.rehighlightBlock(blk)

        # Reveal/hide markers in the current block (handles both
        # cross-line moves and within-line moves that change which
        # element the cursor is inside).
        blk = doc.findBlockByNumber(block_number)
        if blk.isValid():
            self.rehighlightBlock(blk)

    def reset_cursor(self) -> None:
        """
        Clear stored cursor position back to "unknown" (-1, -1).

        Called in NotesView before loading new note content so that the
        document-change-triggered highlightBlock() pass hides all markers in
        the freshly loaded text rather than revealing markers at a stale
        position from the previous note.
        """
        self._cursor_block        = -1
        self._cursor_pos_in_block = -1

    # ── Format builder ─────────────────────────────────────────────────────────

    def _fmt(self, color: str = None, bold: bool = False, italic: bool = False,
             strikethrough: bool = False, bg: str = None,
             font_size: float = None) -> QTextCharFormat:
        """
        Build a QTextCharFormat from readable keyword arguments.

        Args:
            color:         Foreground hex colour string e.g. "#4f8ef7".
            bold:          Apply bold font weight.
            italic:        Apply italic style.
            strikethrough: Draw a line through the text.
            bg:            Background hex colour string.
            font_size:     Font size in points. Used for _hidden_fmt to set a
                           near-zero size so hidden characters take ~0 px of
                           horizontal advance width in the text layout.

        Returns:
            A configured QTextCharFormat ready to pass to setFormat().
        """
        fmt = QTextCharFormat()
        if color:
            fmt.setForeground(QColor(color))
        if bold:
            fmt.setFontWeight(QFont.Weight.Bold)
        if italic:
            fmt.setFontItalic(True)
        if strikethrough:
            fmt.setFontStrikeOut(True)
        if bg:
            fmt.setBackground(QColor(bg))
        if font_size is not None:
            fmt.setFontPointSize(font_size)
        return fmt

    # ── Rule registration ──────────────────────────────────────────────────────

    def _build_rules(self) -> None:
        """
        Register all highlighting rules in priority order.

        Ordering rationale:
          1. Inline rules first — content formatting applied before any overrides.
          2. Bold+italic (***) before bold (**) and italic (*) — the longer
             three-marker pattern must match first so the shorter patterns don't
             consume the outer markers.
          3. Block rules last — overwrite inline formats where they overlap, which
             is intentional (e.g., ==highlight== overrides italic style inside it;
             inline code overrides bold/italic markers within backticks).

        Capture groups in inline patterns:
          Group 0  = entire match (receives full_match_fmt).
          Other groups = specific sub-spans. Groups listed in marker_groups
          receive _hidden_fmt when the cursor is not inside the match span.
        """
        inline = self._inline_rules
        block  = self._block_rules

        # font_size=0.01 makes the hidden character's advance width round to 0 px
        # in the text layout engine (0.01 pt × 96 DPI / 72 ≈ 0.013 px → 0 px).
        # Without this, invisible markers still occupy their full character width
        # and push surrounding text out of position.
        self._hidden_fmt = self._fmt(color=self._HIDDEN_FG, font_size=0.01)

        # ── Headings (#  ##  ### ####  #####  ######) ─────────────────────────
        # Each heading level gets a distinct colour so document structure is
        # immediately visible. The # prefix (group 1) is hidden when the cursor
        # is elsewhere — only the styled heading text remains visible, similar to
        # Obsidian's live preview collapsing the hashes away.
        heading_colors = [
            "#569cd6",   # H1 — blue
            "#4ec9b0",   # H2 — teal
            "#9cdcfe",   # H3 — light blue
            "#ce9178",   # H4 — orange
            "#dcdcaa",   # H5 — yellow
            "#c586c0",   # H6 — purple
        ]
        for level, color in enumerate(heading_colors, start=1):
            hashes = "#" * level
            # Group 1 = hash(es) + mandatory whitespace, group 2 = heading text.
            inline.append((
                QRegularExpression(rf"^({hashes}(?!#)\s)(.*)$"),
                self._fmt(color=color, bold=True),
                [1],   # hide the "# " prefix when cursor is elsewhere
            ))

        # ── Bold + italic combined (*** or ___) ────────────────────────────────
        # Must come before the individual bold/italic rules so the longer
        # three-marker pattern is consumed first and the two-marker rules don't
        # fire on the outer pair of an already-matched bold+italic span.
        # Groups: 1 = opening ***, 2 = content, 3 = closing ***
        inline.append((
            QRegularExpression(r"(\*\*\*)([^*\n]+)(\*\*\*)"),
            self._fmt(color="#dcdcaa", bold=True, italic=True),
            [1, 3],
        ))
        inline.append((
            QRegularExpression(r"(___)([^_\n]+)(___)"),
            self._fmt(color="#dcdcaa", bold=True, italic=True),
            [1, 3],
        ))

        # ── Bold (** or __) ────────────────────────────────────────────────────
        # Groups: 1 = opening **, 2 = content, 3 = closing **
        inline.append((
            QRegularExpression(r"(\*\*)([^*\n]+)(\*\*)"),
            self._fmt(bold=True),
            [1, 3],
        ))
        inline.append((
            QRegularExpression(r"(__)([^_\n]+)(__)"),
            self._fmt(bold=True),
            [1, 3],
        ))

        # ── Italic (* or _) ────────────────────────────────────────────────────
        # Negative lookahead/lookbehind prevents matching ** as two separate *
        # and avoids styling snake_case_identifiers as italic.
        # Groups: 1 = opening *, 2 = content, 3 = closing *
        inline.append((
            QRegularExpression(r"(?<!\*)(\*)(?!\*)([^*\n]+)(?<!\*)(\*)(?!\*)"),
            self._fmt(italic=True),
            [1, 3],
        ))
        inline.append((
            QRegularExpression(r"(?<!_)(_)(?!_)([^_\n]+)(?<!_)(_)(?!_)"),
            self._fmt(italic=True),
            [1, 3],
        ))

        # ── Strikethrough (~~text~~) ────────────────────────────────────────────
        # Groups: 1 = opening ~~, 2 = content, 3 = closing ~~
        inline.append((
            QRegularExpression(r"(~~)([^~\n]+)(~~)"),
            self._fmt(color="#858585", strikethrough=True),
            [1, 3],
        ))

        # ── Markdown links [label](url) ────────────────────────────────────────
        # Groups: 1 = [, 2 = label text, 3 = ](url)
        # When cursor is elsewhere: only the label text is visible in link colour,
        # making the note read almost like rendered HTML inline.
        inline.append((
            QRegularExpression(r"(\[)([^\]\n]*)(\]\([^)\n]*\))"),
            self._fmt(color="#4f8ef7"),
            [1, 3],
        ))

        # ── Obsidian wiki links [[page]] and [[page|alias]] ────────────────────
        # Groups: 1 = [[, 2 = page name / alias text, 3 = ]]
        # When cursor elsewhere: only the page name is visible in purple.
        inline.append((
            QRegularExpression(r"(\[\[)([^\]\n]*)(\]\])"),
            self._fmt(color="#c586c0"),
            [1, 3],
        ))

        # ── Blockquotes (> text) ────────────────────────────────────────────────
        # Groups: 1 = >, 2 = remainder of line
        # When cursor elsewhere: the > glyph disappears; line is green italic.
        inline.append((
            QRegularExpression(r"^(>)(.*)$"),
            self._fmt(color="#608b4e", italic=True),
            [1],
        ))

        # ── Highlight (==text==) — always-visible markers ──────────────────────
        # In block_rules (no hiding) because the gold background (#ffd700) still
        # shows through even if the foreground is hidden, leaving a visible strip.
        # Keeping the == markers visible is cleaner than a partial-hide artefact.
        block.append((
            QRegularExpression(r"==[^=\n]+=+"),
            self._fmt(color="#1e1e1e", bg="#ffd700"),
        ))

        # ── Inline code (`text`) — always-visible backticks ────────────────────
        # In block_rules because the dark background (#2d2d2d) extends under the
        # backtick character; hiding only the foreground leaves a visible background
        # stub. Both backtick and code text are styled together for consistency.
        block.append((
            QRegularExpression(r"`[^`\n]+`"),
            self._fmt(color="#ce9178", bg="#2d2d2d"),
        ))

        # ── Task list — complete [x] or [X] ────────────────────────────────────
        # Must come before the unordered-list rule (which matches the same - bullet)
        # so the full task line gets teal colour, not just the bullet marker.
        block.append((
            QRegularExpression(r"^\s*[-*+]\s\[[xX]\].*$"),
            self._fmt(color="#4ec9b0", bold=True),
        ))

        # ── Task list — incomplete [ ] ──────────────────────────────────────────
        block.append((
            QRegularExpression(r"^\s*[-*+]\s\[ \].*$"),
            self._fmt(color="#888888"),
        ))

        # ── Unordered list bullet markers (-, *, +) ────────────────────────────
        # Only the marker character is highlighted, not the rest of the line,
        # so the text retains its default colour and bold/italic rules can still
        # apply to the content portion.
        block.append((
            QRegularExpression(r"^(\s*)([-*+])(?=\s)"),
            self._fmt(color="#4f8ef7", bold=True),
        ))

        # ── Ordered list markers (1.  2)  etc.) ───────────────────────────────
        block.append((
            QRegularExpression(r"^\s*\d+[.)]\s"),
            self._fmt(color="#4f8ef7"),
        ))

        # ── Horizontal rules (--- or *** or ___) ───────────────────────────────
        block.append((
            QRegularExpression(r"^([-*_]){3,}\s*$"),
            self._fmt(color="#555555"),
        ))

        # ── Tables — data rows (lines wrapped in |) ─────────────────────────────
        block.append((
            QRegularExpression(r"^\|.*\|$"),
            self._fmt(color="#9cdcfe"),
        ))

        # ── Tables — separator rows (|:---|:---:|---:|) ─────────────────────────
        # Applied after data rows so separator lines get a dimmer colour.
        block.append((
            QRegularExpression(r"^\|[-:| ]+\|$"),
            self._fmt(color="#555555"),
        ))

        # ── Footnotes ([^label] reference and definition) ───────────────────────
        block.append((
            QRegularExpression(r"\[\^[^\]\n]+\]"),
            self._fmt(color="#c586c0"),
        ))

        # ── Obsidian comments (%%hidden%%) ──────────────────────────────────────
        # Dimmed so they are visually suppressed — they won't appear in preview.
        block.append((
            QRegularExpression(r"%%[^%\n]*%%"),
            self._fmt(color="#444444"),
        ))

        # ── Escape sequences (\* \_ etc.) ───────────────────────────────────────
        block.append((
            QRegularExpression(r"\\[\\`*_{}\[\]()#+\-.!]"),
            self._fmt(color="#888888"),
        ))

        # ── Formats for fenced code blocks (used directly in highlightBlock) ────
        # Stored separately because they are not applied via the rules loop —
        # the block-state logic in highlightBlock() uses them directly.
        self._code_block_fmt = self._fmt(color="#ce9178", bg="#252526")
        self._code_fence_fmt = self._fmt(color="#555555", bg="#252526")

    # ── Core highlighting logic ────────────────────────────────────────────────

    def highlightBlock(self, text: str) -> None:
        """
        Called by Qt for every line of text when the document changes.

        Step 1 — Fenced code block tracking:
            Check if this line opens or closes a ``` / ~~~ fence.
            Lines inside a fence are styled as code and skip all other rules.
            Qt's per-block integer state carries the in-code-block flag across
            line boundaries between calls.

        Step 2 — Inline rules with cursor-aware marker hiding:
            For each match of an inline rule:
              a. Apply the content format to the entire match span.
              b. If the cursor is NOT within this match span, additionally
                 apply _hidden_fmt to each marker capture group — making the
                 syntax characters invisible (foreground == background colour).

            "Within the match" means:
                match.capturedStart() ≤ cursor_pos_in_block ≤ match.capturedEnd()
            Inclusive on both ends so the cursor resting on the first or last
            character of the markers still counts as "inside."

        Step 3 — Block rules (no hiding):
            Applied unconditionally after inline rules. Where ranges overlap,
            block-rule formats win (e.g., ==highlight== overrides italic colour
            on the same span; inline code overrides bold/italic markers inside
            the backtick pair).
        """
        # ── Step 1: fenced code block ──────────────────────────────────────────
        fence_re = QRegularExpression(r"^(`{3,}|~{3,})")
        in_code  = (self.previousBlockState() == self.STATE_CODE_BLOCK)

        fence_match = fence_re.match(text)
        if fence_match.hasMatch():
            # This line is a fence delimiter (opening or closing).
            self.setFormat(0, len(text), self._code_fence_fmt)
            self.setCurrentBlockState(
                self.STATE_NORMAL if in_code else self.STATE_CODE_BLOCK
            )
            return

        if in_code:
            # Inside a fenced block — style the entire line and carry state forward.
            self.setFormat(0, len(text), self._code_block_fmt)
            self.setCurrentBlockState(self.STATE_CODE_BLOCK)
            return

        self.setCurrentBlockState(self.STATE_NORMAL)

        # Determine cursor context for this block.
        current_block_num = self.currentBlock().blockNumber()
        is_cursor_block   = (current_block_num == self._cursor_block)
        # cursor_pos is the character offset within this line, or -1 if
        # the cursor is on a different line (all markers stay hidden).
        cursor_pos = self._cursor_pos_in_block if is_cursor_block else -1

        # ── Step 2: inline rules (cursor-aware marker hiding) ──────────────────
        for pattern, fmt, marker_groups in self._inline_rules:
            iterator = pattern.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()

                # Apply the content format to the entire matched span.
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)

                # The cursor is "inside" this match if it is on this block AND
                # its character offset falls within [matchStart, matchEnd].
                cursor_in_match = (
                    is_cursor_block
                    and match.capturedStart() <= cursor_pos <= match.capturedEnd()
                )

                if not cursor_in_match:
                    # Hide each syntax marker group by painting it in the
                    # background colour, making it visually invisible.
                    for g in marker_groups:
                        s  = match.capturedStart(g)
                        ln = match.capturedLength(g)
                        if s >= 0 and ln > 0:
                            self.setFormat(s, ln, self._hidden_fmt)

        # ── Step 3: block rules (always applied, override inline formats) ───────
        for pattern, fmt in self._block_rules:
            iterator = pattern.globalMatch(text)
            while iterator.hasNext():
                match = iterator.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)
