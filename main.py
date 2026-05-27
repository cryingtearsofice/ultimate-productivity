"""
main.py — Application entry point for Prodify.

This file is responsible for three things before the window appears:
  1. Initialising (or migrating) the SQLite database so all tables exist.
  2. Creating the QApplication instance that owns the Qt event loop.
  3. Loading the dark stylesheet from styles/dark.qss and applying it
     globally so every widget inherits the theme automatically.

Run the app from the project root with:
    python main.py
"""

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from database.db import init_db
from ui.main_window import MainWindow


def load_stylesheet(app: QApplication) -> None:
    """
    Read styles/dark.qss and apply it to the entire application.

    Qt stylesheets work like CSS — setting one on QApplication cascades it
    down to every widget automatically. We load from a separate .qss file
    instead of inline strings so the theme can be edited without touching
    Python code.

    If the file is missing (e.g. accidental deletion), the app still launches
    with Qt's default style rather than crashing.
    """
    qss_path = Path(__file__).parent / "styles" / "dark.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))


def main() -> None:
    """
    Bootstrap and launch the application.

    Order matters here:
      - init_db() must run before the UI is constructed because the views
        query the database immediately on __init__.
      - QApplication must be created before any QWidget, otherwise Qt raises
        a runtime error.
      - The stylesheet is applied after QApplication is created but before
        the window is shown, so the first paint is already themed.
    """
    # Set up (or migrate) the database before any UI code runs.
    init_db()

    app = QApplication(sys.argv)
    app.setApplicationName("Prodify")
    app.setOrganizationName("Prodify")

    # Render icons and images at the correct resolution on high-DPI screens.
    app.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps)

    load_stylesheet(app)

    window = MainWindow()
    window.show()

    # app.exec() starts the Qt event loop and blocks until the window closes.
    # sys.exit forwards the exit code so the OS knows whether we crashed.
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
