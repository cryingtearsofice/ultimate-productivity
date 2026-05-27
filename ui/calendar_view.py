from datetime import date
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QCalendarWidget, QListWidget, QListWidgetItem, QDialog,
    QLineEdit, QTextEdit, QFormLayout, QDialogButtonBox, QSizePolicy,
    QSplitter,
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor

import database.db as db


class EventDialog(QDialog):
    def __init__(self, parent=None, event=None):
        super().__init__(parent)
        self.setWindowTitle("Event" if event is None else "Edit Event")
        self.setMinimumWidth(400)
        self.event = event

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

        if event:
            self.title_edit.setText(event["title"])
            self.desc_edit.setPlainText(event["description"])
            self.start_edit.setText(event["start_time"])
            self.end_edit.setText(event["end_time"])

    def get_data(self):
        return {
            "title": self.title_edit.text().strip(),
            "description": self.desc_edit.toPlainText().strip(),
            "start_time": self.start_edit.text().strip(),
            "end_time": self.end_edit.text().strip(),
        }


class CalendarView(QWidget):
    def __init__(self):
        super().__init__()
        self._selected_date = date.today().isoformat()
        self._build_ui()
        self._load_events()

    def _build_ui(self):
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(24, 24, 24, 24)
        main_layout.setSpacing(20)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)

        # ── Left: calendar widget ─────────────────────────
        left = QWidget()
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 0, 0)

        title = QLabel("Calendar")
        title.setObjectName("page_title")
        left_layout.addWidget(title)

        self._cal = QCalendarWidget()
        self._cal.setGridVisible(False)
        self._cal.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        self._cal.setMinimumWidth(320)
        self._cal.selectionChanged.connect(self._on_date_selected)
        left_layout.addWidget(self._cal)
        left_layout.addStretch()

        splitter.addWidget(left)

        # ── Right: events panel ───────────────────────────
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(12)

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

        self._event_list = QListWidget()
        self._event_list.setAlternatingRowColors(True)
        self._event_list.setSpacing(2)
        right_layout.addWidget(self._event_list)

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
        splitter.setSizes([360, 640])

        main_layout.addWidget(splitter)

    def _on_date_selected(self):
        qd = self._cal.selectedDate()
        self._selected_date = qd.toString("yyyy-MM-dd")
        self._load_events()

    def _load_events(self):
        self._event_list.clear()
        qd = QDate.fromString(self._selected_date, "yyyy-MM-dd")
        self._date_label.setText(qd.toString("dddd, MMMM d yyyy"))
        events = db.get_events_for_date(self._selected_date)
        for ev in events:
            time_str = ""
            if ev["start_time"]:
                time_str = f"  {ev['start_time']}"
                if ev["end_time"]:
                    time_str += f" – {ev['end_time']}"
            text = f"{'  ' + time_str if time_str else ''}  {ev['title']}"
            if time_str:
                text = f"{ev['start_time']}{'–' + ev['end_time'] if ev['end_time'] else ''}   {ev['title']}"
            else:
                text = ev['title']
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, dict(ev))
            self._event_list.addItem(item)

    def _add_event(self):
        dlg = EventDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.add_event(
                    data["title"], data["description"], self._selected_date,
                    data["start_time"], data["end_time"]
                )
                self._load_events()

    def _edit_event(self):
        item = self._event_list.currentItem()
        if not item:
            return
        ev = item.data(Qt.ItemDataRole.UserRole)
        dlg = EventDialog(self, ev)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["title"]:
                db.update_event(
                    ev["id"], data["title"], data["description"], self._selected_date,
                    data["start_time"], data["end_time"]
                )
                self._load_events()

    def _delete_event(self):
        item = self._event_list.currentItem()
        if not item:
            return
        ev = item.data(Qt.ItemDataRole.UserRole)
        db.delete_event(ev["id"])
        self._load_events()
