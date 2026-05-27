import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from database.db import init_db
from ui.main_window import MainWindow


def load_stylesheet(app):
    qss_path = Path(__file__).parent / "styles" / "dark.qss"
    if qss_path.exists():
        app.setStyleSheet(qss_path.read_text(encoding="utf-8"))


def main():
    init_db()

    app = QApplication(sys.argv)
    app.setApplicationName("Prodify")
    app.setOrganizationName("Prodify")
    app.setAttribute(Qt.ApplicationAttribute.AA_UseHighDpiPixmaps)

    load_stylesheet(app)

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
