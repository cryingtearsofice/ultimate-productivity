from datetime import date, timedelta
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QDialog, QLineEdit, QFormLayout, QDialogButtonBox,
    QScrollArea, QFrame, QSizePolicy, QGridLayout,
)
from PySide6.QtCore import Qt, QDate
from PySide6.QtGui import QColor, QPainter, QBrush, QPen, QFont

import database.db as db

DAYS_SHOWN = 21  # 3 weeks of columns


class HabitDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New Habit")
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("e.g. Exercise, Read, Meditate")
        form.addRow("Habit:", self.name_edit)

        self.color_edit = QLineEdit("#4f8ef7")
        self.color_edit.setPlaceholderText("#rrggbb")
        form.addRow("Color:", self.color_edit)

        layout.addLayout(form)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def get_data(self):
        return {
            "name": self.name_edit.text().strip(),
            "color": self.color_edit.text().strip() or "#4f8ef7",
        }


class DayCell(QWidget):
    SIZE = 28

    def __init__(self, checked: bool, color: str, today: bool = False, parent=None):
        super().__init__(parent)
        self._checked = checked
        self._color = QColor(color)
        self._today = today
        self.setFixedSize(self.SIZE, self.SIZE)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_checked(self, v: bool):
        self._checked = v
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(2, 2, -2, -2)

        if self._checked:
            p.setBrush(QBrush(self._color))
            p.setPen(Qt.PenStyle.NoPen)
        else:
            p.setBrush(QBrush(QColor("#2d2d2d")))
            if self._today:
                p.setPen(QPen(self._color, 1.5))
            else:
                p.setPen(QPen(QColor("#3a3a3a"), 1))

        p.drawRoundedRect(rect, 5, 5)

        if self._checked:
            p.setPen(QPen(QColor("#ffffff"), 1.5))
            cx, cy = rect.center().x(), rect.center().y()
            p.drawLine(cx - 4, cy, cx - 1, cy + 3)
            p.drawLine(cx - 1, cy + 3, cx + 4, cy - 3)


class HabitRow(QWidget):
    def __init__(self, habit, dates, logs, on_toggle, on_delete, parent=None):
        super().__init__(parent)
        self._habit = habit
        self._dates = dates
        self._logs = logs
        self._on_toggle = on_toggle
        self._cells: dict[str, DayCell] = {}

        today = date.today().isoformat()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 4)
        layout.setSpacing(8)

        # Habit name label
        name_lbl = QLabel(habit["name"])
        name_lbl.setFixedWidth(140)
        name_lbl.setStyleSheet(f"font-size: 13px; font-weight: 500; color: {habit['color']};")
        layout.addWidget(name_lbl)

        # Streak
        streak = db.get_habit_streak(habit["id"], today)
        streak_lbl = QLabel(f"🔥 {streak}")
        streak_lbl.setFixedWidth(50)
        streak_lbl.setStyleSheet("font-size: 12px; color: #888888;")
        layout.addWidget(streak_lbl)

        # Day cells
        for d in dates:
            checked = d in logs
            cell = DayCell(checked, habit["color"], today=d == today)
            cell.mousePressEvent = lambda ev, date_str=d, c=cell: self._handle_toggle(date_str, c)
            layout.addWidget(cell)
            self._cells[d] = cell

        layout.addStretch()

        del_btn = QPushButton("✕")
        del_btn.setFixedSize(24, 24)
        del_btn.setObjectName("danger_btn")
        del_btn.setStyleSheet("font-size: 10px; padding: 0;")
        del_btn.clicked.connect(lambda: on_delete(habit["id"]))
        layout.addWidget(del_btn)

    def _handle_toggle(self, date_str, cell):
        checked = db.toggle_habit_log(self._habit["id"], date_str)
        cell.set_checked(checked)
        self._on_toggle()


class HabitsView(QWidget):
    def __init__(self):
        super().__init__()
        self._build_ui()
        self._load_habits()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # ── Header ────────────────────────────────────────
        header = QHBoxLayout()
        title = QLabel("Habits")
        title.setObjectName("page_title")
        header.addWidget(title)
        header.addStretch()

        add_btn = QPushButton("+ Add Habit")
        add_btn.setObjectName("primary_btn")
        add_btn.clicked.connect(self._add_habit)
        header.addWidget(add_btn)

        layout.addLayout(header)

        # ── Date header row ───────────────────────────────
        self._dates = self._get_dates()
        date_header = QHBoxLayout()
        date_header.setContentsMargins(0, 0, 0, 0)
        date_header.setSpacing(8)

        spacer = QLabel()
        spacer.setFixedWidth(140 + 8 + 50 + 8)
        date_header.addWidget(spacer)

        today = date.today().isoformat()
        for d in self._dates:
            dt = date.fromisoformat(d)
            lbl = QLabel(dt.strftime("%d"))
            lbl.setFixedWidth(DayCell.SIZE)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            color = "#4f8ef7" if d == today else "#555555"
            lbl.setStyleSheet(f"font-size: 10px; color: {color};")
            date_header.addWidget(lbl)

        date_header.addStretch()
        layout.addLayout(date_header)

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(sep)

        # ── Scroll area for habits ─────────────────────────
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        self._habits_container = QWidget()
        self._habits_layout = QVBoxLayout(self._habits_container)
        self._habits_layout.setContentsMargins(0, 0, 0, 0)
        self._habits_layout.setSpacing(4)
        self._habits_layout.addStretch()

        scroll.setWidget(self._habits_container)
        layout.addWidget(scroll)

    def _get_dates(self):
        today = date.today()
        start = today - timedelta(days=DAYS_SHOWN - 1)
        return [(start + timedelta(days=i)).isoformat() for i in range(DAYS_SHOWN)]

    def _load_habits(self):
        # Remove all rows except the stretch
        while self._habits_layout.count() > 1:
            item = self._habits_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        habits = db.get_all_habits()
        start_date = self._dates[0]
        end_date = self._dates[-1]

        for habit in habits:
            logs = db.get_habit_logs_for_range(habit["id"], start_date, end_date)
            row = HabitRow(
                habit, self._dates, logs,
                on_toggle=self._load_habits,
                on_delete=self._delete_habit,
            )
            self._habits_layout.insertWidget(self._habits_layout.count() - 1, row)

        if not habits:
            placeholder = QLabel("No habits yet. Add one above!")
            placeholder.setStyleSheet("color: #555555; font-size: 14px;")
            placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._habits_layout.insertWidget(0, placeholder)

    def _add_habit(self):
        dlg = HabitDialog(self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["name"]:
                db.add_habit(data["name"], data["color"])
                self._load_habits()

    def _delete_habit(self, habit_id):
        db.delete_habit(habit_id)
        self._load_habits()
