"""Starts the app: python -m workbench [files]"""

import sys

from PySide6.QtWidgets import QApplication

from .window import Window


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Column workbench")
    app.setStyle("Fusion")          # looks the same on Windows and Linux, in light and dark
    window = Window()
    window.show()
    for path in app.arguments()[1:]:
        window.open(path)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
