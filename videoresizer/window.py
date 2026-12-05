"""VideoResizer editor window and queue orchestration."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from threading import Thread

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
                               QInputDialog, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu,
                               QMessageBox, QPlainTextEdit, QProgressBar, QSlider, QSplitter, QWidget)

from . import prefs
from .canvas import Canvas
from .ffmpeg import EncoderReport, Tools, WINDOWS_ENCODERS, detect_encoders, encoder_label, probe
from .i18n import TEXT
from .inspector import Inspector
from .jobs import ExportRunner, Job
from .model import VIDEO_EXTENSIONS, Media, Settings, native_size, ratio_text
from .preview import Playback
from .theme import icon, icon_pixmap
from .widgets import button, column, frame, label, set_choices, tool

BUILTINS = (
    ("TikTok / Shorts / Reels · 1080 × 1920", replace(Settings(), width=1080, height=1920, ratio="9:16")),
    ("YouTube · 1920 × 1080", replace(Settings(), width=1920, height=1080, ratio="16:9")),
    ("Instagram · 1080 × 1350", replace(Settings(), width=1080, height=1350, ratio="4:5")),
    ("Square · 1080 × 1080", replace(Settings(), width=1080, height=1080, ratio="1:1")),
)
DEFAULT_RULE = "{name}_{ratio}"


def clock(milliseconds: int, show_ms=False) -> str:
    seconds, ms = divmod(max(0, milliseconds), 1000)
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    result = f"{hours:02}:{minutes:02}:{sec:02}" if hours else f"{minutes:02}:{sec:02}"
    return f"{result}.{ms:03}" if show_ms else result


class Window(QMainWindow):
    probed = Signal(list, list)
    encoders_found = Signal(object)

    def __init__(self, paths=()):
        super().__init__()
        self.config = prefs.read()
        self.language = "en" if self.config.get("language") == "en" else "ja"
        self.shared = Settings.load(self.config.get("settings"))
        self.presets = self.config.get("presets", {})
        if not isinstance(self.presets, dict):
            self.presets = {}
        self.folder = str(self.config.get("folder") or "")
        self.rule = str(self.config.get("rule") or DEFAULT_RULE)
        self.jobs: list[Job] = []
        self.index = -1
        self.histories: dict[int, tuple[list[Settings], list[Settings]]] = {}
        self.gesture: tuple[int, Settings] | None = None
        self.pending: list[tuple[Job, Settings]] = []
        self.active_job: Job | None = None
        self.active_settings: Settings | None = None
        self.closing = False
        self.encoders: EncoderReport | None = None
        self.remaining_encoders: tuple[str, ...] = ()
        self.hardware_errors: list[str] = []
        self.tools = Tools.discover()
        self.bindings = []
        self.setWindowTitle("VideoResizer")
        self.setMinimumSize(820, 570)
        size = self.config.get("size")
        if isinstance(size, list) and len(size) == 2 and all(type(n) is int for n in size):
            self.resize(max(820, min(4096, size[0])), max(570, min(2160, size[1])))
        else:
            self.resize(1280, 820)
        self.setAcceptDrops(True)
        self.playback = Playback(self.tools, self)
        self.runner = ExportRunner(self.tools, self)
        self.playback.frame.connect(self.on_frame)
        self.playback.position.connect(self.on_position)
        self.playback.state.connect(self.on_play_state)
        self.playback.error.connect(lambda details: self.show_import_error("preview_error", details))
        self.runner.started.connect(self.on_export_start)
        self.runner.progress.connect(self.on_export_progress)
        self.runner.completed.connect(self.on_export_done)
        self.probed.connect(self.on_probed)
        self.encoders_found.connect(self.on_encoders)
        self.build()
        self.retranslate()
        if self.tools:
            Thread(target=self.check_encoders, daemon=True).start()
        if paths:
            QTimer.singleShot(0, lambda: self.add_files(list(paths)))

    @property
    def selected(self) -> Job | None:
        return self.jobs[self.index] if 0 <= self.index < len(self.jobs) else None

    @property
    def media(self) -> Media | None:
        return self.selected.media if self.selected else None

    @property
    def settings(self) -> Settings:
        return self.selected.settings if self.selected and self.selected.settings is not None else self.shared

    def t(self, key: str) -> str:
        values = TEXT.get(key)
        return values[self.language == "en"] if values else key

    def text(self, key, role=""):
        widget = label(self.t(key), role)
        self.bindings.append((widget, "setText", key))
        return widget

    def action(self, key, callback, glyph="", role=""):
        widget = button(self.t(key), glyph, role)
        widget.clicked.connect(callback)
        self.bindings.append((widget, "setText", key))
        return widget

    def glyph(self, key, callback, name=None, checkable=False):
        widget = tool(name or key, self.t(key), checkable)
        widget.clicked.connect(callback)
        self.bindings.extend(((widget, "setToolTip", key), (widget, "setAccessibleName", key)))
        return widget

    def build(self):
        body = QWidget()
        self.setCentralWidget(body)
        root = column(body, 0, 0)
        root.addWidget(self.build_toolbar())
        self.splitter = QSplitter()
        self.splitter.setChildrenCollapsible(False)
        workspace = QWidget()
        workspace_layout = column(workspace, 0, 9)
        workspace_layout.addWidget(self.build_preview(), 1)
        workspace_layout.addWidget(self.build_queue())
        self.splitter.addWidget(workspace)
        pane = frame("panel")
        inspector_layout = column(pane, 0, 0)
        self.inspector = Inspector(self.t)
        self.inspector.changed.connect(self.commit)
        self.inspector.begin_gesture.connect(self.begin_gesture)
        self.inspector.end_gesture.connect(self.end_gesture)
        self.inspector.folder_requested.connect(self.choose_folder)
        self.inspector.naming_changed.connect(self.set_rule)
        self.inspector.encoder_details_requested.connect(self.show_encoder_details)
        inspector_layout.addWidget(self.inspector)
        self.splitter.addWidget(pane)
        self.splitter.setSizes([894, 350])
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 1)
        inner = QWidget()
        layout = column(inner, 12, 0)
        layout.addWidget(self.splitter, 1)
        root.addWidget(inner, 1)
        root.addWidget(self.build_status())
        self.shortcut("Ctrl+O", self.open_dialog)
        self.shortcut("Ctrl+Return", self.export_selected)
        self.shortcut(QKeySequence.StandardKey.Undo, lambda: self.restore(False))
        self.shortcut(QKeySequence.StandardKey.Redo, lambda: self.restore(True))

    def shortcut(self, key, callback):
        shortcut = QShortcut(QKeySequence(key), self)
        shortcut.activated.connect(callback)

    def build_toolbar(self):
        bar = frame("toolbar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 10, 15, 10)
        row.setSpacing(11)
        logo = label()
        logo.setPixmap(icon_pixmap("brand", 32, scale=2))
        row.addWidget(logo)
        row.addWidget(label("VideoResizer", "brand"))
        separator = frame("vline")
        separator.setFixedHeight(28)
        row.addWidget(separator)
        row.addWidget(self.action("open", self.open_dialog, "open"))
        file_icon = label()
        file_icon.setPixmap(icon_pixmap("film", 17, "#879ab9", 2))
        row.addWidget(file_icon)
        details = QWidget()
        lines = column(details, 0, 1)
        self.filename = label("", "section")
        self.filename.setMaximumWidth(360)
        self.file_meta = label("", "metric")
        lines.addWidget(self.filename)
        lines.addWidget(self.file_meta)
        row.addWidget(details, 1)
        self.preset = self.action("preset", self.show_presets, "chevron")
        row.addWidget(self.preset)
        self.preferences = self.glyph("settings", self.show_preferences)
        row.addWidget(self.preferences)
        self.export = self.action("export", self.export_selected, "export", "primary")
        row.addWidget(self.export)
        return bar

    def build_preview(self):
        box = frame("panel")
        layout = column(box, 0, 0)
        top = QHBoxLayout()
        top.setContentsMargins(12, 6, 9, 6)
        top.setSpacing(2)
        top.addWidget(self.text("preview", "title"))
        self.canvas_metric = label("", "badge")
        top.addSpacing(9)
        top.addWidget(self.canvas_metric)
        top.addStretch()
        self.undo_btn = self.glyph("undo", lambda: self.restore(False))
        self.redo_btn = self.glyph("redo", lambda: self.restore(True))
        top.addWidget(self.undo_btn)
        top.addWidget(self.redo_btn)
        for key in ("compare", "border", "guides", "safe"):
            toggle = self.glyph(key, lambda checked, feature=key: self.set_guide(feature, checked), checkable=True)
            toggle.setChecked(key == "border")
            top.addWidget(toggle)
        self.info_btn = self.glyph("info", self.show_info, "help")
        top.addWidget(self.info_btn)
        layout.addLayout(top)

        self.canvas = Canvas(self.t)
        self.canvas.files.connect(self.add_files)
        self.canvas.open_requested.connect(self.open_dialog)
        self.canvas.drag_started.connect(self.begin_gesture)
        self.canvas.drag_finished.connect(self.end_gesture)
        self.canvas.moved.connect(self.move_canvas)
        self.canvas.zoomed.connect(self.zoom_canvas)
        layout.addWidget(self.canvas, 1)

        timeline = QWidget()
        timeline_layout = column(timeline, 0, 1)
        timeline_layout.setContentsMargins(12, 5, 12, 6)
        self.scrub = QSlider(Qt.Orientation.Horizontal)
        self.scrub.setEnabled(False)
        self.scrub.valueChanged.connect(lambda pos: self.playback.seek(pos, debounce=True))
        timeline_layout.addWidget(self.scrub)
        controls = QHBoxLayout()
        controls.setSpacing(3)
        self.timecode = label("00:00.000  /  00:00", "metric")
        controls.addWidget(self.timecode)
        controls.addStretch()
        self.transport = {}
        for key, callback in (
            ("previous", lambda: self.playback.step(-1)), ("play", self.playback.toggle),
            ("next", lambda: self.playback.step(1)), ("stop", self.playback.stop_playback),
            ("loop", lambda checked: setattr(self.playback, "loop", checked)),
        ):
            control = self.glyph(key, callback, checkable=key == "loop")
            self.transport[key] = control
            controls.addWidget(control)
        controls.addStretch()
        volume_icon = label()
        volume_icon.setPixmap(icon_pixmap("sound", 17, "#a1b0c6", 2))
        controls.addWidget(volume_icon)
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setFixedWidth(63)
        self.volume.setRange(0, 100)
        saved_volume = self.config.get("volume", 65)
        initial_volume = max(0, min(100, saved_volume)) if type(saved_volume) is int else 65
        self.volume.setValue(initial_volume)
        self.playback.audio.setVolume(initial_volume / 100)
        self.volume.valueChanged.connect(lambda value: self.playback.audio.setVolume(value / 100))
        controls.addWidget(self.volume)
        controls.addSpacing(8)
        self.preview_quality = QComboBox()
        self.preview_quality.setFixedWidth(89)
        self.preview_quality.currentIndexChanged.connect(self.set_preview_quality)
        controls.addWidget(self.preview_quality)
        timeline_layout.addLayout(controls)
        layout.addWidget(timeline)
        return box

    def build_queue(self):
        box = frame("panel")
        layout = column(box, 8, 5)
        top = QHBoxLayout()
        self.queue_toggle = self.action("queue", self.toggle_queue, "queue", "ghost")
        self.queue_toggle.setCheckable(True)
        top.addWidget(self.queue_toggle)
        self.queue_count = label("0", "badge")
        top.addWidget(self.queue_count)
        top.addStretch()
        self.queue_add = self.glyph("add", self.open_dialog)
        self.queue_remove = self.glyph("remove", self.remove_selected, "close")
        self.queue_log = self.action("log", self.show_log, role="ghost")
        self.queue_retry = self.action("retry", self.retry_failed, role="ghost")
        self.queue_batch = self.action("batch", self.export_all)
        for widget in (self.queue_add, self.queue_remove, self.queue_log, self.queue_retry, self.queue_batch):
            top.addWidget(widget)
        layout.addLayout(top)
        self.queue_body = QWidget()
        body = column(self.queue_body, 0, 3)
        self.queue = QListWidget()
        self.queue.setAlternatingRowColors(False)
        self.queue.setMaximumHeight(100)
        self.queue.setMinimumHeight(58)
        self.queue.currentRowChanged.connect(self.select)
        body.addWidget(self.queue)
        row = QHBoxLayout()
        self.individual = QCheckBox()
        self.bindings.append((self.individual, "setText", "individual"))
        self.individual.toggled.connect(self.set_individual)
        row.addWidget(self.individual)
        row.addStretch()
        row.addWidget(self.action("folder", self.choose_folder, "open", "ghost"))
        body.addLayout(row)
        layout.addWidget(self.queue_body)
        self.queue_body.hide()
        return box

    def build_status(self):
        footer = frame("footer")
        row = QHBoxLayout(footer)
        row.setContentsMargins(14, 4, 12, 4)
        row.setSpacing(9)
        self.status = label("", "dim")
        self.status.setMinimumWidth(120)
        row.addWidget(self.status, 1)
        self.progress = QProgressBar()
        self.progress.setFixedSize(105, 6)
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        row.addWidget(self.progress)
        self.progress_number = label("0%", "metric")
        row.addWidget(self.progress_number)
        self.progress_info = label("", "metric")
        row.addWidget(self.progress_info)
        self.cancel_btn = self.action("cancel", self.cancel_export, role="ghost")
        row.addWidget(self.cancel_btn)
        row.addWidget(self.text("local", "dim"))
        return footer

    def retranslate(self):
        for widget, method, key in self.bindings:
            getattr(widget, method)(self.t(key))
        self.volume.setToolTip(self.t("sound"))
        self.volume.setAccessibleName(self.t("sound"))
        self.preview_quality.setToolTip(self.t("preview_quality"))
        self.preview_quality.setAccessibleName(self.t("preview_quality"))
        set_choices(self.preview_quality, [(key, self.t(key)) for key in ("auto", "high", "light")], self.playback.quality)
        self.inspector.retranslate()
        self.refresh_editor()
        self.refresh_queue()
        self.status.setText(self.t("idle") if self.tools else self.t("tools_missing"))
        self.on_play_state(self.playback.playing)

    def show_preferences(self):
        menu = QMenu(self)
        languages = menu.addMenu(self.t("language"))
        for key, title in (("ja", "日本語"), ("en", "English")):
            action = languages.addAction(title, lambda lang=key: self.set_language(lang))
            action.setCheckable(True)
            action.setChecked(self.language == key)
        menu.exec(self.preferences.mapToGlobal(self.preferences.rect().bottomLeft()))

    def set_language(self, language):
        if language != self.language:
            self.language = language
            self.retranslate()

    def refresh_editor(self):
        s, m = self.settings, self.media
        self.canvas.configure(s, m)
        self.inspector.configure(s, m, self.encoders)
        self.inspector.folder_name.setText(self.folder or self.t("source_folder"))
        if self.inspector.naming.text() != self.rule:
            self.inspector.naming.setText(self.rule)
        self.canvas_metric.setText(ratio_text(s.width, s.height))
        if m:
            title = self.filename.fontMetrics().elidedText(m.path.name, Qt.TextElideMode.ElideMiddle, 255)
            self.filename.setText(title)
            self.filename.setToolTip(str(m.path))
            rate = f"  ·  {float(m.fps):.3f}".rstrip("0").rstrip(".") + " fps" if m.fps else ""
            self.file_meta.setText(f"{m.width} × {m.height}{rate}" + ("  ·  HDR" if m.hdr else ""))
        else:
            self.filename.setText(self.t("no_media"))
            self.filename.setToolTip("")
            self.file_meta.clear()
        self.scrub.setEnabled(bool(m))
        for button_ in self.transport.values():
            button_.setEnabled(bool(m))
        self.info_btn.setEnabled(bool(m))
        hist = self.histories.get(self.scope(), ([], []))
        self.undo_btn.setEnabled(bool(hist[0]))
        self.redo_btn.setEnabled(bool(hist[1]))
        self.refresh_export_actions()

    def refresh_export_actions(self):
        busy = self.runner.active or bool(self.pending) or self.active_job is not None
        self.export.setEnabled(bool(self.tools and self.media and not busy))
        self.queue_batch.setEnabled(bool(self.tools and any(job.job_status != "done" for job in self.jobs) and not busy))
        self.queue_retry.setEnabled(bool(self.tools and any(job.job_status == "failed" for job in self.jobs) and not busy))
        self.queue_remove.setEnabled(bool(self.selected and not busy))
        self.queue_log.setEnabled(bool(self.selected and self.selected.log))
        self.cancel_btn.setEnabled(busy)

    def on_encoders(self, encoders):
        self.encoders = encoders
        self.refresh_editor()

    def check_encoders(self):
        try:
            self.encoders_found.emit(detect_encoders(self.tools))
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            self.encoders_found.emit(EncoderReport(frozenset(), frozenset(), {"FFmpeg": str(error)}))

    def scope(self):
        return id(self.selected) if self.selected and self.selected.settings is not None else 0

    def store(self, settings):
        if self.scope():
            self.selected.settings = settings
        else:
            self.shared = settings

    def remember(self, scope, old):
        undo, redo = self.histories.setdefault(scope, ([], []))
        undo.append(old)
        del undo[:-100]
        redo.clear()

    def commit(self, settings):
        current = self.settings
        if current != settings:
            scope = self.scope()
            if self.gesture is None or self.gesture[0] != scope:
                self.remember(scope, current)
            self.store(settings)
        self.refresh_editor()

    def begin_gesture(self):
        self.gesture = self.scope(), self.settings

    def end_gesture(self):
        if self.gesture:
            scope, initial = self.gesture
            if self.scope() == scope and initial != self.settings:
                self.remember(scope, initial)
            self.gesture = None
            self.refresh_editor()

    def restore(self, redo):
        self.end_gesture()
        past, future = self.histories.setdefault(self.scope(), ([], []))
        source, destination = (future, past) if redo else (past, future)
        if source:
            destination.append(self.settings)
            self.store(source.pop())
            self.refresh_editor()

    def move_canvas(self, x, y):
        self.inspector.move(x, y)

    def zoom_canvas(self, amount):
        self.inspector.set_zoom(max(10, min(500, self.settings.zoom_x + amount)), "x")

    def set_guide(self, feature, value):
        setattr(self.canvas, feature, value)
        self.canvas.update()

    def on_frame(self, image):
        self.canvas.set_frame(image)

    def on_position(self, ms):
        self.scrub.blockSignals(True)
        self.scrub.setMaximum(min(2**31 - 1, self.playback.duration))
        self.scrub.setValue(ms)
        self.scrub.blockSignals(False)
        self.timecode.setText(f"{clock(ms, True)}  /  {clock(self.playback.duration)}")

    def on_play_state(self, playing):
        key = "pause" if playing else "play"
        widget = self.transport["play"]
        widget.setIcon(icon(key))
        widget.setToolTip(self.t(key))
        widget.setAccessibleName(self.t(key))

    def set_preview_quality(self):
        quality = self.preview_quality.currentData()
        if quality and quality != self.playback.quality:
            self.playback.quality = quality
            self.playback.start(self.playback.playing)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and self.media and not isinstance(self.focusWidget(), (QLineEdit, QComboBox)):
            self.playback.toggle()
            return
        super().keyPressEvent(event)

    def open_dialog(self):
        patterns = " ".join(f"*.{ext}" for ext in sorted(VIDEO_EXTENSIONS))
        paths, _ = QFileDialog.getOpenFileNames(self, self.t("open"), "", f"{self.t('video_filter')} ({patterns})")
        if paths:
            self.add_files(paths)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.add_files([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
        event.acceptProposedAction()

    def add_files(self, paths):
        if not self.tools:
            self.show_import_error("tools_missing")
            return
        candidates, rejected = [], []
        for value in dict.fromkeys(paths):
            try:
                path = Path(value).resolve()
                if path.suffix[1:].lower() not in VIDEO_EXTENSIONS or not path.is_file():
                    rejected.append((path.name, "unsupported"))
                elif path not in candidates:
                    candidates.append(path)
            except (OSError, RuntimeError, ValueError) as error:
                rejected.append((Path(value).name, str(error)))
        if not candidates:
            self.show_import_error("unsupported", "\n".join(f"{name}: {self.t(reason)}" for name, reason in rejected))
            return
        self.status.setText(self.t("reading"))

        def work():
            found, errors = [], rejected.copy()
            for path in candidates:
                try:
                    found.append(probe(self.tools, path))
                except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
                    errors.append((path.name, str(error)))
            self.probed.emit(found, errors)

        Thread(target=work, daemon=True).start()

    def on_probed(self, found, errors):
        paths = {job.media.path for job in self.jobs}
        added = [Job(media) for media in found if media.path not in paths]
        first = len(self.jobs)
        self.jobs.extend(added)
        self.refresh_queue()
        if added:
            self.queue.setCurrentRow(first)
        elif found:
            self.queue.setCurrentRow(next(i for i, job in enumerate(self.jobs) if job.media.path == found[0].path))
        if len(self.jobs) > 1:
            self.queue_toggle.setChecked(True)
            self.toggle_queue()
        if errors:
            message = "\n".join(f"{name}: {self.t(error)}" for name, error in errors)
            self.show_import_error("read_failed", message)
        elif self.media:
            self.status.setText(self.t("hdr_block") if self.media.hdr else self.t("idle"))
            self.status.setToolTip(str(self.media.path))

    def show_import_error(self, key, details=""):
        message = self.t(key)
        self.status.setText(message)
        self.status.setToolTip(details or message)
        dialog = QMessageBox(QMessageBox.Icon.Warning, "VideoResizer", message, QMessageBox.StandardButton.Ok, self)
        if details:
            dialog.setDetailedText(details)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    def refresh_queue(self):
        self.queue.blockSignals(True)
        self.queue.clear()
        for job in self.jobs:
            status = self.t(job.job_status)
            item = QListWidgetItem(f"{job.media.path.name}    ·    {status}")
            item.setToolTip(str(job.result or job.media.path))
            self.queue.addItem(item)
        self.queue.setCurrentRow(self.index)
        self.queue.blockSignals(False)
        self.queue_count.setText(str(len(self.jobs)))
        self.individual.blockSignals(True)
        self.individual.setChecked(bool(self.selected and self.selected.settings is not None))
        self.individual.setEnabled(bool(self.selected))
        self.individual.blockSignals(False)
        self.refresh_export_actions()

    def select(self, row):
        self.end_gesture()
        old_media = self.media
        self.index = row
        if self.media and self.settings.ratio == "source" and old_media != self.media:
            self.store(self.adapt(self.settings, self.media))
        if self.media != old_media:
            if self.media:
                self.playback.set_media(self.media)
                self.status.setText(self.t("hdr_block") if self.media.hdr else self.t("idle"))
            else:
                self.playback.clear_media()
        self.refresh_editor()
        self.refresh_queue()

    def adapt(self, settings, media):
        if settings.ratio != "source":
            return settings
        width, height = native_size(media)
        factor = min(1, 8192 / max(width, height))
        return replace(settings, width=max(2, round(width * factor)), height=max(2, round(height * factor)))

    def toggle_queue(self):
        self.queue_body.setVisible(self.queue_toggle.isChecked())

    def remove_selected(self):
        if not self.selected or self.runner.active:
            return
        row = self.index
        old = self.jobs.pop(row)
        self.histories.pop(id(old), None)
        self.index = -1
        self.refresh_queue()
        if self.jobs:
            self.queue.setCurrentRow(min(row, len(self.jobs) - 1))
        else:
            self.playback.clear_media()
            self.refresh_editor()

    def set_individual(self, selected):
        if not self.selected:
            return
        self.end_gesture()
        if selected:
            self.selected.settings = self.settings
        else:
            self.selected.settings = None
            self.histories.pop(id(self.selected), None)
        self.refresh_editor()

    def choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, self.t("folder"), self.folder or "")
        if folder:
            self.folder = folder
            self.refresh_editor()

    def set_rule(self, value):
        self.rule = value

    def show_presets(self):
        menu = QMenu(self)
        for name, settings in BUILTINS:
            menu.addAction(name, lambda s=settings: self.commit(s))
        if self.presets:
            menu.addSeparator()
            for name in sorted(self.presets):
                menu.addAction(name, lambda key=name: self.apply_preset(key))
        menu.addSeparator()
        menu.addAction(self.t("save_preset"), self.save_preset)
        delete = menu.addAction(self.t("delete_preset"), self.delete_preset)
        delete.setEnabled(bool(self.presets))
        menu.exec(self.preset.mapToGlobal(self.preset.rect().bottomLeft()))

    def apply_preset(self, key):
        record = self.presets[key]
        if isinstance(record, dict):
            self.folder = str(record.get("folder") or "")
            self.rule = str(record.get("rule") or DEFAULT_RULE)
            settings = Settings.load(record.get("settings"))
            self.commit(self.adapt(settings, self.media) if self.media else settings)

    def save_preset(self):
        name, ok = QInputDialog.getText(self, self.t("save_preset"), self.t("preset_name"))
        name = name.strip()
        if not ok or not name:
            return
        if name in self.presets:
            if QMessageBox.question(self, self.t("preset"), self.t("replace_preset")) != QMessageBox.StandardButton.Yes:
                return
        self.presets[name] = {"settings": self.settings.as_json(), "folder": self.folder, "rule": self.rule}
        self.save_preferences()

    def delete_preset(self):
        name, ok = QInputDialog.getItem(self, self.t("delete_preset"), self.t("preset_name"),
                                        sorted(self.presets), editable=False)
        if ok and name in self.presets:
            del self.presets[name]
            self.save_preferences()

    def show_info(self):
        m = self.media
        if not m:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.t("info"))
        dialog.setMinimumWidth(435)
        layout = column(dialog, 16)
        title = label(m.path.name, "title")
        title.setWordWrap(True)
        layout.addWidget(title)
        form = QFormLayout()
        items = {
            "resolution": f"{m.width} × {m.height} px",
            "aspect_info": f"{m.dar.numerator}:{m.dar.denominator}",
            "SAR": f"{m.sar.numerator}:{m.sar.denominator}",
            "frame_rate": f"{float(m.fps):.3f} fps  ({m.fps})" if m.fps else "—",
            "duration": clock(round(m.duration * 1000), True),
            "video_codec": m.codec,
            "audio_codec": ", ".join(f"{track.codec.upper()} · {track.channels} ch" for track in m.audio) or "—",
            "bitrate": f"{m.bitrate / 1000:,.0f} kb/s" if m.bitrate else "—",
            "file_size": f"{m.size / 1024**2:,.2f} MiB  ({m.size:,} B)",
            "rotation_info": f"{m.rotation:g}°",
            "colorspace": m.colorspace or "—",
            "primaries": m.primaries or "—",
            "transfer": m.transfer or "—",
            "color_range": m.color_range or "—",
        }
        for key, value in items.items():
            form.addRow(self.t(key), label(value))
        layout.addLayout(form)
        if m.hdr:
            note = self.text("hdr_block", "dim")
            note.setWordWrap(True)
            layout.addWidget(note)
        dialog.exec()

    def show_log(self):
        if not self.selected or not self.selected.log:
            return
        self.show_text(self.t("log"), self.t(self.selected.log))

    def show_encoder_details(self):
        if not self.encoders:
            return
        lines = []
        for backend in sorted(WINDOWS_ENCODERS):
            detail = self.encoders.errors.get(backend, "hardware_probe_ok")
            lines.append(f"{encoder_label(backend)} ({backend})\n{self.t(detail)}")
        if error := self.encoders.errors.get("FFmpeg"):
            lines.insert(0, self.t(error))
        self.show_text(self.t("encoder_details"), "\n\n".join(lines))

    def show_text(self, title, text):
        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        dialog.resize(620, 345)
        layout = column(dialog, 12)
        view = QPlainTextEdit(text)
        view.setReadOnly(True)
        layout.addWidget(view)
        dialog.exec()

    def export_selected(self):
        self.start_batch([self.selected] if self.selected else [])

    def export_all(self):
        self.start_batch([job for job in self.jobs if job.job_status != "done"])

    def retry_failed(self):
        self.start_batch([job for job in self.jobs if job.job_status == "failed"])

    def start_batch(self, jobs):
        if not self.tools or self.runner.active or self.active_job or not jobs:
            return
        self.run_folder = Path(self.folder) if self.folder else None
        self.run_rule = self.rule.strip() or DEFAULT_RULE
        self.pending = [(job, self.adapt(job.settings or self.shared, job.media)) for job in jobs]
        self.launch_next()

    def launch_next(self):
        if self.closing:
            self.pending.clear()
        if not self.pending:
            self.active_job = None
            self.active_settings = None
            self.refresh_export_actions()
            if self.closing:
                self.close()
            return
        job, settings = self.pending.pop(0)
        self.active_job, self.active_settings = job, settings
        self.hardware_errors.clear()
        self.remaining_encoders = ()
        if (sys.platform == "win32" and settings.hardware and settings.encoder == "auto" and self.encoders):
            self.remaining_encoders = self.encoders.choices(settings.codec)
        job.job_status, job.log, job.result = "working", "", None
        self.refresh_queue()
        self.start_active_export()

    def start_active_export(self):
        job, settings = self.active_job, self.active_settings
        if self.remaining_encoders:
            choice, *remaining = self.remaining_encoders
            self.remaining_encoders = tuple(remaining)
            settings = replace(settings, encoder=choice)
        allowed = None
        if self.encoders:
            allowed = self.encoders.compiled if sys.platform == "win32" else self.encoders.available
            if not allowed and "FFmpeg" in self.encoders.errors:
                allowed = None
        try:
            self.runner.start(job.media, settings, allowed, self.run_folder or job.media.path.parent, self.run_rule)
        except (OSError, ValueError, RuntimeError) as error:
            reason = str(error)
            self.on_export_done("failed", None, reason, "")
            if not self.pending and not self.runner.active and reason in TEXT:
                self.status.setText(self.t(reason))

    def on_export_start(self, destination):
        backend = f" · {encoder_label(self.runner.encoder)}" if sys.platform == "win32" else ""
        self.status.setText(f"{self.t('preparing')}{backend}")
        self.status.setToolTip(destination)
        self.progress.setValue(0)
        self.progress_number.setText("0%")
        self.progress_info.setText(Path(destination).name)
        self.refresh_export_actions()

    def on_export_progress(self, progress, speed, elapsed, eta):
        percent = round(progress * 100)
        self.progress.setValue(percent)
        self.progress_number.setText(f"{percent}%")
        name = Path(self.status.toolTip()).name
        remaining = clock(round(eta * 1000)) if eta >= 0 else "—"
        backend = f" · {encoder_label(self.runner.encoder)}" if sys.platform == "win32" else ""
        self.status.setText(f"{self.t('working')}{backend} · {name}")
        self.progress_info.setText(f"{speed or '—'}   {self.t('elapsed')} {clock(round(elapsed * 1000))}   {self.t('remaining')} {remaining}")

    def on_export_done(self, status, result, log, encoder):
        job, settings = self.active_job, self.active_settings
        hardware_failed = status == "failed" and (
            encoder in WINDOWS_ENCODERS or encoder.endswith("_videotoolbox")
            or (sys.platform == "win32" and log == "hardware_unavailable"))
        if job and hardware_failed and not self.closing:
            if encoder in WINDOWS_ENCODERS:
                self.hardware_errors.append(f"{encoder_label(encoder)} ({encoder})\n{self.t(log)}")
                if self.remaining_encoders:
                    self.start_active_export()
                    return
                log = "\n\n".join(self.hardware_errors)
            if self.offer_cpu_fallback(log):
                self.pending.insert(0, (job, replace(settings, hardware=False, encoder="auto")))
        if job:
            job.job_status, job.result, job.log = status, result, log
        self.active_job, self.active_settings = None, None
        if result:
            self.progress.setValue(100)
            self.progress_number.setText("100%")
            backend = f" · {encoder_label(encoder)}" if sys.platform == "win32" else ""
            self.status.setText(f"{self.t(status)}{backend} · {result.name}")
            self.status.setToolTip(str(result))
        else:
            self.progress.setValue(0)
            self.progress_number.setText("0%")
            self.status.setText(self.t(status))
            self.status.setToolTip(self.t(log))
        self.progress_info.clear()
        self.refresh_queue()
        QTimer.singleShot(0, self.launch_next)

    def offer_cpu_fallback(self, log):
        dialog = QMessageBox(QMessageBox.Icon.Warning, self.t("failed"), self.t("fallback"),
                             QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, self)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        if log:
            dialog.setDetailedText(self.t(log))
        return dialog.exec() == QMessageBox.StandardButton.Yes

    def cancel_export(self):
        self.pending.clear()
        if self.runner.active:
            self.runner.cancel()
        else:
            self.refresh_export_actions()

    def save_preferences(self):
        data = {"version": 1, "settings": self.shared.as_json(), "folder": self.folder,
                "rule": self.rule, "language": self.language, "presets": self.presets,
                "size": [self.width(), self.height()], "volume": self.volume.value()}
        try:
            prefs.write(data)
        except OSError as error:
            self.status.setText(str(error))

    def closeEvent(self, event):
        if self.runner.active:
            if QMessageBox.question(self, "VideoResizer", self.t("exit_active")) == QMessageBox.StandardButton.Yes:
                self.closing = True
                self.cancel_export()
            event.ignore()
            return
        self.playback.clear_media()
        self.save_preferences()
        super().closeEvent(event)
