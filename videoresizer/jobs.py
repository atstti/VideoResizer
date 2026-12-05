"""Queue data and nonblocking progress from FFmpeg."""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from threading import Event, Thread
from time import monotonic

from PySide6.QtCore import QObject, QProcess, Signal

from .ffmpeg import Output, Tools, choose_encoder, export_command, output_stem
from .model import Media, Settings, ai_eligible, use_ai_upscale, validate


@dataclass
class Job:
    media: Media
    settings: Settings | None = None
    job_status: str = "ready"
    result: Path | None = None
    log: str = ""


class ExportRunner(QObject):
    started = Signal(str)
    progress = Signal(float, str, float, float)
    completed = Signal(str, object, str, str)
    prepared = Signal(object, object, str)
    ai_progress = Signal(float)
    ai_completed = Signal(object, int, str)

    def __init__(self, tools: Tools | None, parent=None):
        super().__init__(parent)
        self.tools = tools
        self.active = False
        self.cancelled = Event()
        self.output = None
        self.encoder = ""
        self.process = None
        self.log = ""
        self.remainder = ""
        self.fields: dict[str, str] = {}
        self.start_time = 0.0
        self.duration = 0.0
        self.prepared.connect(self.launch)
        self.ai_progress.connect(self.report_ai_progress)
        self.ai_completed.connect(self.ai_finished)

    def start(self, media: Media, settings: Settings, encoders: frozenset[str] | None,
              folder: Path, rule: str) -> None:
        if not self.tools or self.active:
            raise RuntimeError("tools_missing")
        validate(settings, media)
        ai = use_ai_upscale(media, settings)
        if ai and not ai_eligible(media):
            raise ValueError("upscale_ai_limit")
        encoder = choose_encoder(settings, encoders)
        self.active = True
        self.cancelled.clear()
        self.encoder = encoder
        self.duration = media.duration
        self.log = self.remainder = ""
        self.fields.clear()
        self.start_time = monotonic()
        stem = output_stem(media, settings, rule)
        self.started.emit(str(folder / f"{stem}.{settings.container}"))

        def prepare() -> None:
            output = None
            try:
                output = Output(folder, stem, settings.container, settings)
                if ai:
                    from .super_resolution import enhanced_size, run_export

                    size = enhanced_size(media, settings)
                    command = export_command(self.tools, media, settings, encoder, output.temp, output.backdrop,
                                             ai_size=size)
                    code, log = run_export(self.tools, media, command, size, self.cancelled, self.ai_progress.emit)
                    self.ai_completed.emit(output, code, log)
                else:
                    command = export_command(self.tools, media, settings, encoder, output.temp, output.backdrop)
                    self.prepared.emit(output, command, "")
            except Exception as error:
                self.prepared.emit(output, None, str(error))

        Thread(target=prepare, daemon=True).start()

    def launch(self, output, command, error: str) -> None:
        self.output = output
        if self.cancelled.is_set() or not command:
            self.finish("cancelled" if self.cancelled.is_set() else "failed", None, error, encoder_ran=False)
            return
        process = QProcess(self)
        self.process = process
        if sys.platform == "win32" and hasattr(process, "setCreateProcessArgumentsModifier"):
            def set_flag(args):
                args.flags |= subprocess.CREATE_NO_WINDOW
            process.setCreateProcessArgumentsModifier(set_flag)
        process.readyReadStandardOutput.connect(self.read_progress)
        process.readyReadStandardError.connect(self.read_log)
        process.finished.connect(self.process_finished)
        process.errorOccurred.connect(self.process_error)
        process.start(command[0], command[1:])

    def read_log(self) -> None:
        if self.process:
            chunk = bytes(self.process.readAllStandardError()).decode("utf-8", errors="replace")
            self.log = (self.log + chunk)[-48000:]

    def read_progress(self) -> None:
        if self.process:
            self.parse_progress(bytes(self.process.readAllStandardOutput()))

    def parse_progress(self, chunk: bytes) -> None:
        self.remainder += chunk.decode("utf-8", errors="replace")
        while "\n" in self.remainder:
            line, self.remainder = self.remainder.split("\n", 1)
            key, _, value = line.strip().partition("=")
            self.fields[key] = value
            if key != "progress":
                continue
            timestamp = self.fields.get("out_time_us", "0")
            seconds = max(0, int(timestamp) / 1e6) if timestamp.lstrip("-").isdigit() else 0
            speed = self.fields.get("speed", "").strip()
            rate = speed.removesuffix("x")
            try:
                eta = max(0.0, self.duration - seconds) / float(rate)
            except (ValueError, ZeroDivisionError):
                eta = -1.0
            done = min(0.999, seconds / self.duration) if self.duration > 0 else 0
            self.progress.emit(done, speed, monotonic() - self.start_time, eta)
            self.fields.clear()

    def report_ai_progress(self, seconds: float) -> None:
        elapsed = monotonic() - self.start_time
        rate = seconds / elapsed if elapsed > 0 else 0
        eta = max(0.0, self.duration - seconds) / rate if rate > 0 else -1
        done = min(0.99, seconds / self.duration) if self.duration > 0 else 0
        self.progress.emit(done, f"{rate:.2f}x" if rate else "", elapsed, eta)

    def cancel(self) -> None:
        self.cancelled.set()
        if self.process:
            self.process.kill()

    def process_error(self, error: QProcess.ProcessError) -> None:
        if self.process and error == QProcess.ProcessError.FailedToStart:
            self.finish("failed", None, self.process.errorString(), encoder_ran=False)

    def process_finished(self, exit_code: int, status: QProcess.ExitStatus) -> None:
        self.read_log()
        self.finish_export(exit_code or int(status != QProcess.ExitStatus.NormalExit))

    def ai_finished(self, output: Output, exit_code: int, log: str) -> None:
        self.output, self.log = output, log
        self.finish_export(exit_code)

    def finish_export(self, exit_code: int) -> None:
        if self.cancelled.is_set():
            self.finish("cancelled", None, self.log)
        elif exit_code:
            self.finish("failed", None, self.log or f"FFmpeg exit code {exit_code}")
        else:
            try:
                result = self.output.publish()
            except OSError as error:
                self.finish("failed", None, str(error), encoder_ran=False)
            else:
                self.finish("done", result, self.log)

    def finish(self, status: str, result: Path | None, log: str, *, encoder_ran: bool = True) -> None:
        if self.process:
            self.process.deleteLater()
            self.process = None
        if self.output:
            try:
                self.output.cleanup()
            except OSError as error:
                log = f"{log}\n{error}"
            self.output = None
        self.active = False
        self.completed.emit(status, result, log, self.encoder if encoder_ran else "")
