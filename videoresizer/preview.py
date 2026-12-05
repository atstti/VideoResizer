"""Bounded FFmpeg video decoding and Qt playback controls."""
from __future__ import annotations

from math import ceil
from queue import Empty, Full, Queue
import subprocess
from tempfile import TemporaryFile
from threading import Event, Lock, Thread
from time import monotonic

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer

from .ffmpeg import LOCAL, Tools, file_input, full_range, matrix_name, process_options
from .model import Media, source_size

PREVIEW_RATE = 24


class Decoder:
    def __init__(self, tools: Tools, media: Media, start: int, playing: bool, quality: str):
        bound = {"auto": 720 if max(media.width, media.height) >= 3000 else 960,
                 "high": 1080, "light": 480}[quality]
        width, height = source_size(media)
        scale = min(1, bound / max(width, height))
        self.width, self.height = max(1, round(width * scale)), max(1, round(height * scale))
        self.items: Queue[bytes] = Queue(maxsize=4)
        self.stop = Event()
        self.done = Event()
        self.error = ""
        self.process = None
        self.lock = Lock()
        fps = f",fps={PREVIEW_RATE}" if playing else ""
        filters = (f"scale={self.width}:{self.height}:flags=bilinear:"
                   f"in_color_matrix={matrix_name(media)}:in_range={'pc' if full_range(media) else 'tv'},"
                   f"setsar=1{fps}")
        command = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-filter_threads", "2",
                   "-ss", f"{start / 1000:.6f}", *file_input(media.path, clear_rotation=True),
                   "-map", f"0:{media.index}", "-an", "-vf", filters, "-fps_mode", "passthrough"]
        if not playing:
            command.extend(("-frames:v", "1"))
        command.extend(("-threads:v", "1", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"))
        Thread(target=self.read, args=(command,), daemon=True).start()

    def read(self, command: list[str]) -> None:
        try:
            with TemporaryFile() as log, subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=log, **process_options()
            ) as process:
                with self.lock:
                    self.process = process
                    if self.stop.is_set() and process.poll() is None:
                        process.kill()
                size = self.width * self.height * 3
                while not self.stop.is_set():
                    data = process.stdout.read(size)
                    if len(data) != size:
                        break
                    while not self.stop.is_set():
                        try:
                            self.items.put(data, timeout=0.1)
                            break
                        except Full:
                            continue
                if process.wait() and not self.stop.is_set():
                    log.seek(max(0, log.tell() - 4096))
                    self.error = log.read().decode("utf-8", errors="replace").strip() or "FFmpeg"
        except OSError as error:
            self.error = str(error)
        finally:
            self.done.set()

    def cancel(self) -> None:
        self.stop.set()
        with self.lock:
            if self.process and self.process.poll() is None:
                try:
                    self.process.kill()
                except ProcessLookupError:
                    pass


class Playback(QObject):
    frame = Signal(QImage)
    position = Signal(int)
    state = Signal(bool)
    error = Signal(str)
    stepped = Signal(int, int)

    def __init__(self, tools: Tools | None, parent=None):
        super().__init__(parent)
        self.tools = tools
        self.media = None
        self.decoder: Decoder | None = None
        self.current = 0
        self.playing = False
        self.loop = False
        self.quality = "auto"
        self.from_ms = 0
        self.step_id = 0
        self.stepped.connect(self.apply_step)
        self.frame_count = 0
        self.clock = None
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(.65)
        self.player.setAudioOutput(self.audio)
        self.timer = QTimer(self)
        self.timer.setInterval(12)
        self.timer.timeout.connect(self.poll)
        self.seek_timer = QTimer(self)
        self.seek_timer.setSingleShot(True)
        self.seek_timer.setInterval(80)
        self.seek_timer.timeout.connect(lambda: self.start(self.playing))

    @property
    def duration(self) -> int:
        return ceil(self.media.duration * 1000) if self.media else 0

    def set_media(self, media: Media) -> None:
        self.cancel()
        self.media = media
        self.current = 0
        self.player.setSource(QUrl.fromLocalFile(str(media.path)) if media.audio else QUrl())
        self.position.emit(0)
        self.start(False)

    def clear_media(self) -> None:
        self.cancel()
        self.media = None
        self.current = 0
        self.playing = False
        self.player.stop()
        self.player.setSource(QUrl())
        self.state.emit(False)
        self.position.emit(0)

    def cancel(self) -> None:
        self.step_id += 1
        self.seek_timer.stop()
        self.timer.stop()
        self.player.pause()
        if self.decoder:
            self.decoder.cancel()
            self.decoder = None

    def start(self, playing: bool) -> None:
        if self.media is None or self.tools is None:
            return
        self.cancel()
        self.playing = playing
        self.state.emit(playing)
        self.from_ms = self.current
        self.frame_count = 0
        self.clock = None
        self.decoder = Decoder(self.tools, self.media, self.current, playing, self.quality)
        self.timer.start()

    def seek(self, milliseconds: int, debounce: bool = False) -> None:
        if not self.media:
            return
        self.current = max(0, min(milliseconds, max(0, self.duration - self.frame_ms())))
        self.position.emit(self.current)
        if debounce:
            self.cancel()
            self.seek_timer.start()
        else:
            self.start(self.playing)

    def frame_ms(self) -> int:
        return max(1, round(1000 / float(self.media.fps or 30))) if self.media else 33

    def step(self, direction: int) -> None:
        if not self.media or not self.tools:
            return
        self.cancel()
        self.playing = False
        self.state.emit(False)
        media, current, ticket = self.media, self.current, self.step_id

        def find_frame() -> None:
            timestamp = media.start + current / 1000
            start = max(media.start, timestamp - 2)
            end = timestamp + 3
            command = [self.tools.ffprobe, "-v", "error", *LOCAL, "-select_streams", str(media.index),
                       "-read_intervals", f"{start:.6f}%{end:.6f}", "-show_frames",
                       "-show_entries", "frame=best_effort_timestamp_time", "-of", "csv=p=0", str(media.path)]
            try:
                result = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace",
                                        timeout=6, **process_options())
                times = {float(value) for line in result.stdout.splitlines()
                         if (value := line.partition(",")[0]) and value != "N/A"}
            except (OSError, ValueError, subprocess.TimeoutExpired):
                times = set()
            if direction > 0:
                target = min((value for value in times if value > timestamp + .001), default=timestamp)
            else:
                target = max((value for value in times if value < timestamp - .001), default=timestamp)
            self.stepped.emit(ticket, max(0, int((target - media.start) * 1000 + .000001)))

        Thread(target=find_frame, daemon=True).start()

    def apply_step(self, ticket: int, position: int) -> None:
        if ticket == self.step_id:
            self.seek(position)

    def toggle(self) -> None:
        if not self.media:
            return
        if self.playing:
            self.cancel()
            self.playing = False
            self.state.emit(False)
        else:
            if self.duration and self.current >= self.duration - self.frame_ms():
                self.current = 0
            self.start(True)

    def stop_playback(self) -> None:
        self.playing = False
        self.seek(0)

    def poll(self) -> None:
        decoder = self.decoder
        if decoder is None:
            return
        now = monotonic()
        if self.clock is not None and self.frame_count > (now - self.clock) * PREVIEW_RATE:
            return
        raw = None
        try:
            raw = decoder.items.get_nowait()
            self.frame_count += 1
            if self.clock is not None:
                target = int((now - self.clock) * PREVIEW_RATE) + 1
                while self.frame_count < target:
                    raw = decoder.items.get_nowait()
                    self.frame_count += 1
        except Empty:
            pass
        if raw is None:
            if not decoder.done.is_set():
                return
            if decoder.error:
                self.error.emit(decoder.error)
            if self.playing and self.loop and self.frame_count:
                self.seek(0)
            else:
                self.cancel()
                self.playing = False
                self.state.emit(False)
            return
        image = QImage(raw, decoder.width, decoder.height, 3 * decoder.width, QImage.Format.Format_RGB888)
        self.frame.emit(image.copy())
        if not self.playing:
            return
        if self.clock is None:
            self.clock = now
            if self.media.audio:
                self.player.setPosition(self.from_ms)
                self.player.play()
        self.current = min(self.duration or 2**31 - 1,
                           self.from_ms + round((self.frame_count - 1) * 1000 / PREVIEW_RATE))
        self.position.emit(self.current)
