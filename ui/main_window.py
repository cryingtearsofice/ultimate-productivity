"""
ui/main_window.py — Root window and sidebar navigation for Prodify.

Layout overview:
    ┌─────────────┬───────────────────────────────────────┐
    │   Sidebar   │                                       │
    │  (fixed     │        QStackedWidget (content)       │
    │   200 px)   │   shows one page at a time            │
    │             │                                       │
    └─────────────┴───────────────────────────────────────┘

The sidebar contains a NavButton for each page. Clicking a button calls
_switch_page(), which updates the QStackedWidget index and toggles the
"active" CSS property on all buttons so the stylesheet can highlight the
currently selected one.

Adding a new page in the future:
  1. Import the new view class at the top of this file.
  2. Add a ("icon", "Label") entry to NAV_ITEMS.
  3. Add an instance of the new view to self._pages in _build_ui().
  The index in NAV_ITEMS and self._pages must match.
"""

from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QPushButton, QLabel, QStackedWidget, QFrame,
)
from PySide6.QtCore import Qt

from ui.calendar_view import CalendarView
from ui.notes_view import NotesView
from ui.tasks_view import TasksView


# Each tuple defines one sidebar entry: (emoji icon, display label).
# The order here must exactly match the order of pages in self._pages.
NAV_ITEMS = [
    ("📅", "Calendar"),
    ("📝", "Notes"),
    ("✅", "Tasks"),
]


class NavButton(QPushButton):
    """
    A sidebar navigation button that can be toggled between active and
    inactive visual states without being a checkable button.

    We avoid Qt's built-in checkable/exclusive button group because the
    stylesheet property approach gives finer control over the active style
    (defined in dark.qss as QPushButton[active="true"]).

    set_active() forces Qt to re-evaluate the stylesheet for this widget
    by calling unpolish() + polish(). This is necessary because Qt caches
    style computations and won't automatically re-check dynamic properties
    when they change at runtime.
    """

    def __init__(self, icon: str, label: str, parent=None):
        super().__init__(f"  {icon}  {label}", parent)
        self.setCheckable(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(40)

    def set_active(self, active: bool) -> None:
        """Update the 'active' CSS property and force the stylesheet to repaint."""
        self.setProperty("active", "true" if active else "false")
        # unpolish removes the cached style, polish reapplies it with the new property.
        self.style().unpolish(self)
        self.style().polish(self)


class MainWindow(QMainWindow):
    """
    The top-level application window.

    Owns the sidebar widget and the QStackedWidget that holds all page views.
    Page views (CalendarView, NotesView, TasksView) are instantiated once at
    startup and kept alive for the lifetime of the app — their state (e.g.
    which note is selected) is preserved when switching between pages.
    """

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Prodify")
        self.setMinimumSize(1100, 700)
        self.resize(1280, 800)

        self._build_ui()
        # Show the Calendar page by default on launch.
        self._switch_page(0)

    def _build_ui(self) -> None:
        """
        Construct the top-level layout: sidebar on the left, content stack on
        the right. The sidebar has a fixed width; the stack stretches to fill
        the remaining space (stretch factor 1).
        """
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.setCentralWidget(root)

        # ── Sidebar ───────────────────────────────────────────────────────────
        # The "sidebar" objectName is referenced by dark.qss to apply the
        # darker background (#181818) that distinguishes it from the content area.
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 0, 16)
        sidebar_layout.setSpacing(0)

        # App title at the top of the sidebar.
        title = QLabel("Prodify")
        title.setObjectName("app_title")
        sidebar_layout.addWidget(title)

        # Small "MENU" section label above the nav buttons.
        nav_label = QLabel("MENU")
        nav_label.setObjectName("section_label")
        sidebar_layout.addWidget(nav_label)

        # Create one NavButton per page and store references so _switch_page()
        # can update their active state later.
        self._nav_buttons: list[NavButton] = []
        for idx, (icon, label) in enumerate(NAV_ITEMS):
            btn = NavButton(icon, label)
            # Use a default argument (i=idx) to capture the current index value
            # in the closure — without it, all lambdas would reference the same
            # final value of idx after the loop ends.
            btn.clicked.connect(lambda _, i=idx: self._switch_page(i))
            sidebar_layout.addWidget(btn)
            self._nav_buttons.append(btn)

        # Push a horizontal separator to the bottom of the sidebar.
        sidebar_layout.addStretch()
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.HLine)
        sidebar_layout.addWidget(sep)

        # ── Content stack ─────────────────────────────────────────────────────
        # QStackedWidget shows exactly one child widget at a time. Each page
        # is added in the same order as NAV_ITEMS so the index always matches.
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
        root_layout.addWidget(self._stack, 1)  # stretch=1 fills all remaining space

    def _switch_page(self, index: int) -> None:
        """
        Display the page at the given index and update button highlight states.

        Args:
            index: Zero-based index matching NAV_ITEMS and self._pages.
        """
        self._stack.setCurrentIndex(index)
        for i, btn in enumerate(self._nav_buttons):
            btn.set_active(i == index)
