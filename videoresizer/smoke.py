"""End-to-end package check used by the native build workflow."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import sys
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QApplication, QFileDialog

from .ffmpeg import probe


def check_package(window, source: Path, report: Path) -> None:
    report.write_text("Waiting for the dropped video.", encoding="utf-8")
    source = source.resolve()
    if not window.tools:
        report.write_text("FFmpeg and FFprobe were not found.", encoding="utf-8")
        QTimer.singleShot(0, lambda: QApplication.exit(1))
        return
    if getattr(sys, "frozen", False):
        bundle = Path(sys.executable).resolve().parent
        if sys.platform == "darwin":
            bundle = bundle.parent
        if any(not Path(tool).resolve().is_relative_to(bundle)
               for tool in (window.tools.ffmpeg, window.tools.ffprobe)):
            report.write_text("The packaged app did not use its bundled tools.", encoding="utf-8")
            QTimer.singleShot(0, lambda: QApplication.exit(1))
            return

    def drop():
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(source))])
        args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        enter = QDragEnterEvent(QPoint(120, 120), *args)
        QApplication.sendEvent(window.canvas, enter)
        if not enter.isAccepted():
            finish("Drag enter was rejected.")
            return
        QApplication.sendEvent(window.canvas, QDropEvent(QPointF(120, 120), *args))

    phase = "drop"
    timer = QTimer(window)

    def finish(error=""):
        timer.stop()
        report.write_text(error or "OK\n", encoding="utf-8")
        QApplication.exit(1 if error else 0)

    def advance():
        nonlocal phase
        if phase == "drop" and window.media and not window.canvas.frame.isNull():
            phase = "picker"
            window.remove_selected()
            report.write_text("Waiting for the selected video.", encoding="utf-8")
            with patch.object(QFileDialog, "getOpenFileNames", return_value=([str(source)], "")):
                window.open_dialog()
        elif phase == "picker" and window.media and not window.canvas.frame.isNull():
            phase = "export"
            report.write_text("Waiting for the exported video.", encoding="utf-8")
            window.folder = str(report.parent)
            window.rule = "package-check"
            window.commit(replace(window.settings, width=256, height=144, upscale=True))
            window.export_selected()
        elif phase == "export":
            job = window.selected
            if job.job_status == "failed":
                finish(job.log)
            elif job.result:
                media = probe(window.tools, job.result)
                if (media.width, media.height, media.codec) == (256, 144, "h264"):
                    finish()
                else:
                    finish("Export format did not match the smoke test settings.")

    timer.timeout.connect(advance)
    timer.start(50)
    QTimer.singleShot(0, drop)
    QTimer.singleShot(30_000, lambda: finish(f"Timed out in {phase}: {window.status.toolTip()}"))
