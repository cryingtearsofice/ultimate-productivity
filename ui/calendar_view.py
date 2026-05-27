"""
ui/calendar_view.py — Calendar page for browsing dates and managing events.

Layout:
    ┌────────────────────┬──────────────────────────────────┐
    │  QCalendarWidget   │  Date heading + event list       │
    │  (click a day)     │  + Add / Edit / Delete buttons   │
    └────────────────────┴──────────────────────────────────┘

The two panels sit inside a QSplitter so the user can drag the divider
to resize them. The calendar always reflects the currently selected date,
and the event list reloads every time the selection changes.

Events are stored with ISO-8601 date strings (YYYY-MM-DD) so they sort and
compare correctly as plain text in SQLite.
"""

from datetime import date
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCalendarWidget, QListWidget, QListWidgetItem, QDialog,
    QLineEdit, QTextEdit, QFormLayout, QDialogButtonBox, QSplitter,
)
from PySide6.QtCore import Qt, QDate

import database.db as db


class EventDialog(QDialog):
    """
    Modal dialog for creating or editing a single calendar event.

    Pass an existing event row as the 'event' argument to open in edit mode —
    the fields will be pre-populated with the current values. Leave 'event'
    as None (default) to open a blank create form.

    Call get_data() after exec() returns Accepted to read the user's input.
    """

    def __init__(self, parent=None, event=None):
        super().__init__(parent)
        self.setWindowTitle("New Event" if event is None else "Edit Event")
        self.setMinimumWidth(400)
        self.event = event  # Stored in case the caller needs the original data.

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.title_edit = QLineEdit()
        self.title_edit.setPlaceholderText("Event title")
        form.addRow("Title:", self.title_edit)

        self.desc_edit = QTextEdit()
        self.desc_edit.setPlaceholderText("Description (optional)")
        self.desc_edit.setMaximumHeight(80)
        form.addRow("Description:", self.desc_edit)

        # Times are entered as free-text strings (e.g. "09:00") rather than
        # a QTimeEdit to keep the UI lightweight. They are stored as-is in the
        # database and displayed directly in the event list.
        self.start_edit = QLineEdit()
        self.start_edit.setPlaceholderText("e.g. 09:00")
        form.addRow("Start time:", self.start_edit)

        self.end_edit = QLineEdit()
        self.end_edit.setPlaceholderText("e.g. 10:30")
        form.addRow("End time:", self.end_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        # If editing an existing event, pre-fill all fields with current values.
        if event:
            self.title_edit.setText(event["title"])
            self.desc_edit.setPlainText(event["description"])
            self.start_edit.setText(event["start_time"])
            self.end_edit.setText(event["end_time"])

    def get_data(self) -> dict:
        """
        Return the current form values as a plain dict.
        .strip() removes accidental leading/trailing whitespace from text fields.
        """
        return {
            "title":       self.title_edit.text().strip(),
            "description": self.desc_edit.toPlainText().strip(),
            "start_time":  self.start_edit.text().strip(),
            "end_time":    self.end_edit.text().strip(),
        }


class CalendarView(QWidget):
    """
    The Calendar page widget.

    Responsibilities:
      - Maintain self._selected_date (ISO-8601 string) in sync with the
        QCalendarWidget selection.
      - Reload the event list from the database whenever the date changes.
      - Provide Add / Edit / Delete actions that commit changes immediately
        (no draft state — events are either saved or discarded via Cancel).
    """

    def __init__(self):
        super().__init__()
        # Start on today's date so the app opens to something useful.
        self._selected_date = date.today().isoformat()
        self._build_ui()
        self._load_events()

    def _build_ui(self) -> None:
        """Build the two-panel splitter layout."""
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(20)

        # QSplitter lets the user drag the divider between the calendar and
        # the event list. setChildrenCollapsible(False) prevents either panel
        # from being collapsed to zero width accidentally.
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # ── Left panel: Qt calendar widget ───────────────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("Calendar")
        title.setObjectName("page_title")
        left_layout.addWidget(title)

        self._cal = QCalendarWidget()
        self._cal.setGridVisible(False)
        # Hide the week-number column on the left side of the calendar grid.
        self._cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self._cal.setMinimumWidth(320)
        self._cal.selectionChanged.connect(self._on_date_selected)
        left_layout.addWidget(self._cal)
        left_layout.addStretch()  # Push the calendar to the top, not stretched.

        splitter.addWidget(left)

        # ── Right panel: event list for the selected day ──────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)

        # Header row: date label on the left, "Add Event" button on the right.
        header = QHBoxLayout()
        self._date_label = QLabel()
        self._date_label.setObjectName("page_title")
        self._date_label.setStyleSheet("font-size: 17px;")
        header.addWidget(self._date_label)
        header.addStretch()

        add_btn = QPushButton("+ Add Event")
        add_btn.setObjectName("primary_btn")
        add_btn.clicked.connect(self._add_event)
        header.addWidget(add_btn)
        right_layout.addLayout(header)

        # The list shows events as plain text items. Each item stores the full
        # event dict in its UserRole data so Edit/Delete can retrieve the id.
        self._event_list = QListWidget()
        self._event_list.setAlternatingRowColors(True)
        self._event_list.setSpacing(2)
        right_layout.addWidget(self._event_list)

        # Edit and Delete act on whichever item is currently selected in the list.
        action_row = QHBoxLayout()
        edit_btn = QPushButton("Edit")
        edit_btn.clicked.connect(self._edit_event)
        del_btn = QPushButton("Delete")
        del_btn.setObjectName("danger_btn")
        del_btn.clicked.connect(self._delete_event)
        action_row.addWidget(edit_btn)
        action_row.addWidget(del_btn)
        action_row.addStretch()
        right_layout.addLayout(action_row)

        splitter.addWidget(right)
        # Give the event panel roughly twice the initial width of the calendar.
        splitter.setSizes([360, 640])

        main_layout.addWidget(splitter)

    def _on_date_selected(self) -> None:
        """
        Called whenever the user clicks a new day in the QCalendarWidget.
        Converts the Qt QDate to an ISO-8601 string and reloads the event list.
        """
        qd = self._cal.selectedDate()
        self._selected_date = qd.toString("yyyy-MM-dd")
        self._load_events()

    def _load_events(self) -> None:
        """
        Query the database for events on self._selected_date and populate
        the list widget. Also updates the date heading above the list.

        Each list item stores the full event dict in Qt.ItemDataRole.UserRole
        so that the Edit and Delete handlers can access all fields (including
        the database id) without a second query.
        """
        self._event_list.clear()

        # Update the heading to the long human-readable date (e.g. "Tuesday, May 27 2025").
        qd = QDate.fromString(self._selected_date, "yyyy-MM-dd")
        self._date_label.setText(qd.toString("dddd, MMMM d yyyy"))

        events = db.get_events_for_date(self._selected_date)
        for ev in events:
            # Build the display string: "09:00–10:30   Team standup"
            # or just the title if no time was set.
            if ev["start_time"]:
                time_part = ev["start_time"]
                if ev["end_time"]:
                    time_part += "–" + ev["end_time"]
                text = f"{time_part}   {ev['title']}"
            else:
                text = ev["title"]

            item = QListWidgetItem(text)
            # Store the full row dict so Edit/Delete don't need to re-query.
            item.setData(Qt.ItemDataRole.UserRole, dict(ev))
            self._event_list.addItem(item)

    def _add_event(self) -> None:
        """Open a blank EventDialog; on OK, write the new event to the database."""
        dlg = EventDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:  # Ignore the save if the user left the title empty.
                db.add_event(
                    data["title"], data["description"], self._selected_date,
                    data["start_time"], data["end_time"]
                )
                self._load_events()

    def _edit_event(self) -> None:
        """
        Open EventDialog pre-filled with the selected event's data.
        On OK, overwrite the event in the database and refresh the list.
        Does nothing if no item is selected.
        """
        item = self._event_list.currentItem()
        if not item:
            return
        ev = item.data(Qt.ItemDataRole.UserRole)
        dlg = EventDialog(self, ev)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.update_event(
                    ev["id"], data["title"], data["description"],
                    self._selected_date, data["start_time"], data["end_time"]
                )
                self._load_events()

    def _delete_event(self) -> None:
        """
        Delete the selected event from the database immediately (no confirmation
        dialog). Does nothing if no item is selected.
        """
        item = self._event_list.currentItem()
        if not item:
            return
        ev = item.data(Qt.ItemDataRole.UserRole)
        db.delete_event(ev["id"])
        self._load_events()
