"""Application entry point for source runs and PyInstaller."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from videoresizer.theme import apply_theme
from videoresizer.window import Window


def main() -> int:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("VideoResizer")
    app.setApplicationDisplayName("VideoResizer")
    font = QFont()
    font.setFamilies(["Inter", "Segoe UI", "Hiragino Sans", "Noto Sans CJK JP", "sans-serif"])
    font.setPixelSize(13)
    app.setFont(font)
    smoke = "--smoke-test" in sys.argv[1:]
    with TemporaryDirectory(prefix="videoresizer-ui-") as assets:
        apply_theme(app, Path(assets))
        window = Window([] if smoke else sys.argv[1:])
        window.show()
        if smoke:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(450, app.quit)
        return app.exec()


if __name__ == "__main__":
    sys.exit(main())
