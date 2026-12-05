"""Frame-wise Real-ESRGAN enhancement with timestamped pipes to FFmpeg."""
from __future__ import annotations

import os
import subprocess
from contextlib import suppress
from math import ceil
from pathlib import Path
from tempfile import TemporaryFile
from threading import Event, Thread
from types import SimpleNamespace

import av
import numpy as np
import onnxruntime as ort
from PIL import Image

from .ffmpeg import Tools, file_input, matrix_name, process_options
from .model import Media, Settings, native_size, placement, rotated_size

SCALE = 4
TILE = 224
# A pixel can depend on pixels up to 34 inputs away in this network.
HALO = 34
MODEL = Path(__file__).resolve().parents[1] / "assets" / "realesr-general-x4v3.onnx"


def enhanced_size(media: Media, settings: Settings) -> tuple[int, int]:
    rect = placement(media, settings)
    width, height = rotated_size(*native_size(media), settings.rotation)
    factor = min(SCALE, max(rect.w / width, rect.h / height))
    return ceil(media.width * factor), ceil(media.height * factor)


class SuperResolution:
    def __init__(self):
        ort.disable_telemetry_events()
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(6, os.cpu_count() or 1)
        options.enable_mem_pattern = False
        available = ort.get_available_providers()
        preferred = [("DmlExecutionProvider", {}),
                     ("CoreMLExecutionProvider", {"ModelFormat": "MLProgram"})]
        providers = [(name, config) for name, config in preferred if name in available]
        providers.append(("CPUExecutionProvider", {}))
        try:
            self.session = ort.InferenceSession(str(MODEL), sess_options=options, providers=providers)
        except Exception as exc:
            raise RuntimeError("upscale_ai_model") from exc

    def frame(self, rgb: np.ndarray, size: tuple[int, int], cancelled: Event) -> np.ndarray | None:
        height, width, _ = rgb.shape
        result = np.empty((height * SCALE, width * SCALE, 3), dtype=np.uint8)
        for y in range(0, height, TILE):
            y_end = min(y + TILE, height)
            top, bottom = max(0, y - HALO), min(height, y_end + HALO)
            for x in range(0, width, TILE):
                if cancelled.is_set():
                    return None
                x_end = min(x + TILE, width)
                left, right = max(0, x - HALO), min(width, x_end + HALO)
                patch = rgb[top:bottom, left:right].transpose(2, 0, 1)[None]
                tensor = np.ascontiguousarray(patch, dtype=np.float32) / 255
                predicted = self.session.run(["upscaled"], {"rgb": tensor})[0]
                crop = predicted[0, :, (y - top) * SCALE:(y_end - top) * SCALE,
                                 (x - left) * SCALE:(x_end - left) * SCALE].transpose(1, 2, 0)
                result[y * SCALE:y_end * SCALE, x * SCALE:x_end * SCALE] = np.clip(np.rint(crop * 255), 0, 255)
        if size != (width * SCALE, height * SCALE):
            return np.asarray(Image.fromarray(result).resize(size, Image.Resampling.LANCZOS))
        return result


def enhance_stream(reader, writer, model: SuperResolution, size: tuple[int, int], cancelled: Event, on_frame) -> None:
    # Windows pipe objects can report themselves as seekable even though seeking fails.
    input_pipe = SimpleNamespace(read=reader.read)
    output_pipe = SimpleNamespace(write=writer.write)
    with av.open(input_pipe, format="nut") as source, av.open(output_pipe, "w", format="nut") as target:
        original = source.streams.video[0]
        stream = target.add_stream("rawvideo", rate=original.average_rate or 30)
        stream.width, stream.height = size
        stream.pix_fmt = "rgb24"
        stream.time_base = stream.codec_context.time_base = original.time_base
        first_pts = None
        for frame in source.decode(original):
            rgb = model.frame(frame.to_ndarray(format="rgb24"), size, cancelled)
            if rgb is None:
                return
            enhanced = av.VideoFrame.from_ndarray(rgb, format="rgb24")
            enhanced.pts, enhanced.time_base = frame.pts, frame.time_base
            for packet in stream.encode(enhanced):
                packet.duration = frame.duration
                target.mux(packet)
            if frame.pts is not None:
                if first_pts is None:
                    first_pts = frame.pts
                on_frame(float((frame.pts - first_pts) * frame.time_base))
        target.mux(stream.encode())


def run_export(tools: Tools, media: Media, command: list[str], size: tuple[int, int],
               cancelled: Event, on_frame) -> tuple[int, str]:
    model = SuperResolution()
    if cancelled.is_set():
        return 1, ""
    decode = [tools.ffmpeg, "-hide_banner", "-nostdin", "-v", "error", "-copyts", "-start_at_zero",
              *file_input(media.path, clear_rotation=True), "-map", f"0:{media.index}", "-filter_threads", "2",
              "-vf", f"scale=iw:ih:in_color_matrix={matrix_name(media)}:out_range=pc,format=rgb24,setsar=1",
              "-fps_mode", "passthrough", "-enc_time_base:v", "filter", "-c:v", "rawvideo", "-threads:v", "1",
              "-f", "nut", "pipe:1"]
    with TemporaryFile() as decoding_log, TemporaryFile() as encoding_log:
        reader = subprocess.Popen(decode, stdout=subprocess.PIPE, stderr=decoding_log, **process_options())
        writer = None
        watcher = None
        finished = Event()
        try:
            writer = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=encoding_log,
                                      **process_options())

            def watch():
                while not finished.wait(0.1):
                    if cancelled.is_set():
                        writer.kill()
                    if cancelled.is_set() or writer.poll() is not None:
                        reader.kill()
                        return

            watcher = Thread(target=watch, daemon=True)
            watcher.start()
            transfer_error = None
            try:
                enhance_stream(reader.stdout, writer.stdin, model, size, cancelled, on_frame)
            except (OSError, av.FFmpegError) as error:
                if cancelled.is_set():
                    return 1, ""
                # PyAV can wrap a closed encoder pipe in an FFmpegError.
                transfer_error = error
            finally:
                with suppress(BrokenPipeError):
                    writer.stdin.close()
            returncode = writer.wait()
            decoder_exit = reader.wait()
            messages = []
            for log in (decoding_log, encoding_log):
                log.seek(max(0, log.tell() - 24000))
                messages.append(log.read().decode("utf-8", errors="replace").strip())
            if transfer_error and not returncode:
                raise RuntimeError(messages[0] or str(transfer_error)) from transfer_error
            if decoder_exit and not returncode:
                raise RuntimeError(messages[0] or "FFmpeg could not decode the complete source video.")
            return returncode, "\n".join(filter(None, messages))
        finally:
            finished.set()
            for process in (reader, writer):
                if process is not None:
                    process.kill()
                    process.wait()
            if watcher:
                watcher.join()
            for pipe in (reader.stdout, writer.stdin if writer else None):
                if pipe and not pipe.closed:
                    try:
                        pipe.close()
                    except BrokenPipeError:
                        pass
