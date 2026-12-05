"""Application entry point for source runs and PyInstaller."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QStandardPaths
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
    arguments = sys.argv[1:]
    smoke = arguments[:1] == ["--smoke-test"]
    if smoke:
        QStandardPaths.setTestModeEnabled(True)
    with TemporaryDirectory(prefix="videoresizer-ui-") as assets:
        apply_theme(app, Path(assets))
        window = Window([] if smoke else arguments)
        window.show()
        if smoke and len(arguments) == 3:
            from videoresizer.smoke import check_package
            check_package(window, Path(arguments[1]), Path(arguments[2]))
        elif smoke:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(450, app.quit)
        return app.exec()


if __name__ == "__main__":
    sys.exit(main())
