from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QPushButton, QLabel, QStackedWidget, QFrame,
)
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QIcon

from ui.calendar_view import CalendarView
from ui.notes_view import NotesView
from ui.tasks_view import TasksView


NAV_ITEMS = [
    ("📅", "Calendar"),
    ("📝", "Notes"),
    ("✅", "Tasks"),
]


class NavButton(QPushButton):
    def __init__(self, icon, label, parent=None):
        super().__init__(f"  {icon}  {label}", parent)
        self.setCheckable(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)

    def set_active(self, active: bool):
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Prodify")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 800)

        self._build_ui()
        self._switch_page(0)

    def _build_ui(self):
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        # ── Sidebar ──────────────────────────────────────
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 16)
        sidebar_layout.setSpacing(0)

        title = QLabel("Prodify")
        title.setObjectName("app_title")
        sidebar_layout.addWidget(title)

        nav_label = QLabel("MENU")
        nav_label.setObjectName("section_label")
        sidebar_layout.addWidget(nav_label)

        self._nav_buttons = []
        for idx, (icon, label) in enumerate(NAV_ITEMS):
            btn = NavButton(icon, label)
            btn.clicked.connect(lambda _, i=idx: self._switch_page(i))
            sidebar_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        sidebar_layout.addStretch()

        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sidebar_layout.addWidget(sep)

        # ── Content stack ─────────────────────────────────
        self._stack = QStackedWidget()
        self._stack.setObjectName("content")

        self._pages = [
            CalendarView(),
            NotesView(),
            TasksView(),
        ]
        for page in self._pages:
            self._stack.addWidget(page)

        root_layout.addWidget(sidebar)
        root_layout.addWidget(self._stack, 1)

    def _switch_page(self, index: int):
        self._stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == index)
