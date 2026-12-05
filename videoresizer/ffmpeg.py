"""FFmpeg discovery, filter graphs and transactional output."""
from __future__ import annotations

import errno
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from tempfile import mkstemp

from .backdrop import blur_sigma, solid_color, static_backdrop
from .model import COPY_AUDIO, FPS, PROFILES, Media, Rect, Settings, placement, ratio_text, rotated_size, source_size, upscale_amount, validate

LOCAL = ["-protocol_whitelist", "file,pipe"]
HW_SUFFIXES = {
    "darwin": ("videotoolbox",),
    "win32": ("nvenc", "qsv", "amf"),
}
HW_LABELS = {"videotoolbox": "Apple VideoToolbox", "nvenc": "NVIDIA NVENC",
             "qsv": "Intel Quick Sync", "amf": "AMD AMF"}
WINDOWS_ENCODERS = frozenset(f"{codec}_{suffix}" for codec in ("h264", "hevc") for suffix in HW_SUFFIXES["win32"])


def encoder_label(encoder: str) -> str:
    return HW_LABELS.get(encoder.rsplit("_", 1)[-1], encoder)


@dataclass(frozen=True)
class EncoderReport:
    compiled: frozenset[str]
    available: frozenset[str]
    errors: dict[str, str]

    def choices(self, codec: str) -> tuple[str, ...]:
        verified = hw_choices(codec, self.available)
        if sys.platform != "win32":
            return verified
        return (*verified, *(backend for backend in hw_choices(codec, self.compiled) if backend not in verified))



def process_options() -> dict:
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}


@dataclass(frozen=True)
class Tools:
    ffmpeg: str
    ffprobe: str

    @classmethod
    def discover(cls) -> Tools | None:
        app = Path(sys.executable).resolve().parent
        roots = []
        if override := os.environ.get("VIDEORESIZER_FFMPEG_DIR"):
            roots.append(Path(override).expanduser())
        if getattr(sys, "frozen", False):
            roots.extend((app / "bin", app, Path(sys._MEIPASS) / "bin", app.parent / "Resources" / "bin"))
        roots.extend((Path(__file__).resolve().parents[1] / "bin",
                      Path("/opt/homebrew/bin"), Path("/usr/local/bin")))
        ext = ".exe" if sys.platform == "win32" else ""
        for root in roots:
            pair = [root / (name + ext) for name in ("ffmpeg", "ffprobe")]
            if all(path.is_file() and os.access(path, os.X_OK) for path in pair):
                return cls(*(str(path.resolve()) for path in pair))
        ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
        return cls(ffmpeg, ffprobe) if ffmpeg and ffprobe else None


def probe(tools: Tools, path: Path) -> Media:
    result = subprocess.run(
        [tools.ffprobe, "-v", "error", *LOCAL, "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, encoding="utf-8", errors="replace", timeout=30, **process_options(),
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip())
    return Media.from_probe(path, json.loads(result.stdout))


def device_args(encoder: str) -> list[str]:
    if encoder in ("h264_qsv", "hevc_qsv"):
        return ["-init_hw_device", "qsv=intel:hw_any,child_device_type=d3d11va"]
    return []


def detect_encoders(tools: Tools) -> EncoderReport:
    result = subprocess.run([tools.ffmpeg, "-hide_banner", "-encoders"], capture_output=True,
                            encoding="utf-8", errors="replace", timeout=10, **process_options())
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or "encoder_unavailable")
    compiled = frozenset(re.findall(r"^ V\S{5}\s+(\w+)", result.stdout, re.MULTILINE))
    supported = {"libx264", "libx265", "prores_ks"} & compiled
    suffixes = HW_SUFFIXES.get(sys.platform, ())
    errors = {}

    def probe_backend(suffix: str) -> list[tuple[str, str]]:
        results = []
        for codec in ("h264", "hevc"):
            encoder = f"{codec}_{suffix}"
            if encoder not in compiled:
                results.append((encoder, "encoder_unavailable"))
                continue
            fixture = "color=size=128x128:rate=30"
            options = []
            if encoder in WINDOWS_ENCODERS:
                sample = Settings(width=640, height=384, codec=codec, fps="30")
                fixture = f"testsrc2=size={sample.width}x{sample.height}:rate=30"
                options = ["-pix_fmt", "nv12", *quality_args(sample, encoder), "-abort_on", "empty_output_stream"]
            command = [tools.ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", *device_args(encoder),
                       "-f", "lavfi", "-i", fixture, "-frames:v", "3", "-c:v", encoder,
                       *options, "-f", "null", "-"]
            try:
                checked = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                         encoding="utf-8", errors="replace", timeout=8, **process_options())
                detail = (checked.stderr.strip()[-4000:] or "hardware_probe_failed") if checked.returncode else ""
            except subprocess.TimeoutExpired:
                detail = "hardware_probe_timeout"
            except OSError as error:
                detail = str(error)
            results.append((encoder, detail))
        return results

    if suffixes:
        with ThreadPoolExecutor(max_workers=len(suffixes)) as pool:
            for results in pool.map(probe_backend, suffixes):
                for encoder, detail in results:
                    if detail:
                        errors[encoder] = detail
                    else:
                        supported.add(encoder)
    return EncoderReport(compiled, frozenset(supported), errors)


def available_encoders(tools: Tools) -> frozenset[str]:
    return detect_encoders(tools).available


def hw_choices(codec: str, encoders: frozenset[str]) -> tuple[str, ...]:
    return tuple(f"{codec}_{suffix}" for suffix in HW_SUFFIXES.get(sys.platform, ())
                 if f"{codec}_{suffix}" in encoders)


def choose_encoder(settings: Settings, encoders: frozenset[str] | None) -> str:
    if settings.codec in PROFILES:
        choice = "prores_ks"
    elif not settings.hardware:
        choice = "libx264" if settings.codec == "h264" else "libx265"
    else:
        choices = hw_choices(settings.codec, encoders or frozenset())
        choice = choices[0] if choices and settings.encoder == "auto" else settings.encoder
        if choice not in choices:
            raise ValueError("hardware_unavailable")
    if encoders is not None and choice not in encoders:
        raise ValueError("encoder_unavailable")
    return choice


def rotation_filters(angle: float, size: tuple[int, int]) -> list[str]:
    a = angle % 360
    if a == 0:
        return []
    if a in (90, 270):
        return ["transpose=clock" if a == 90 else "transpose=cclock"]
    if a == 180:
        return ["hflip", "vflip"]
    width, height = rotated_size(*size, a)
    return [f"rotate={a:.8f}*PI/180:ow={width}:oh={height}:c=black"]


def file_input(path: Path, *, clear_rotation: bool = False) -> list[str]:
    options = ["-noautorotate", "-display_rotation", "0"] if clear_rotation else []
    return [*LOCAL, *options, "-i", str(path.resolve())]


def matrix_name(media: Media) -> str:
    return {"bt709": "bt709", "bt2020nc": "bt2020", "bt2020c": "bt2020",
            "fcc": "fcc", "smpte240m": "smpte240m"}.get(media.colorspace, "bt601")


def full_range(media: Media) -> bool:
    return media.color_range == "pc" or media.pixel_format.startswith(("yuvj", "rgb", "bgr", "gbr"))


def color_tags(media: Media) -> dict[str, str]:
    space = {"gbr": "smpte170m", "bt2020c": "bt2020nc"}.get(media.colorspace, media.colorspace)
    tags = {"colorspace": space, "color_primaries": media.primaries, "color_trc": media.transfer}
    return {key: value for key, value in tags.items()
            if value not in {"unknown", "unspecified", "reserved"} and re.fullmatch(r"[a-z0-9-]+", value)}


def solid_yuv(media: Media, settings: Settings, bit_depth: int) -> tuple[int, int, int]:
    kr, kb = {"bt709": (.2126, .0722), "bt2020": (.2627, .0593),
              "smpte240m": (.212, .087), "fcc": (.30, .11)}.get(matrix_name(media), (.299, .114))
    r, g, b = (v / 255 for v in solid_color(settings))
    luma = kr * r + (1 - kr - kb) * g + kb * b
    cb, cr = (b - luma) / (2 * (1 - kb)), (r - luma) / (2 * (1 - kr))
    scale = 1 << (bit_depth - 8)
    if full_range(media):
        top = (1 << bit_depth) - 1
        return round(top * luma), round(top * (cb + .5)), round(top * (cr + .5))
    return tuple(round(v * scale) for v in (16 + 219 * luma, 128 + 224 * cb, 128 + 224 * cr))


def scaled_clip(rect: Rect, visible: Rect, *, enhancement: float = 0.0) -> str:
    filters = []
    flags = "lanczos"
    if enhancement:
        threshold = 0.07 * enhancement
        filters.append(f"deblock=filter=weak:block=8:alpha={threshold:.4f}:beta=0.04:gamma=0.04:planes=1")
        # Use only spatial smoothing, as zero temporal strength invokes FFmpeg's defaults.
        luma = 0.8 + 2.4 * enhancement
        chroma = 0.8 + 1.6 * enhancement
        filters.append(f"hqdn3d={luma:.4f}:{chroma:.4f}:0.001:0.001")
        filters.append(f"unsharp=lx=5:ly=5:la={0.28 * enhancement:.4f}")
        flags = "spline+accurate_rnd"
    filters.extend((f"scale={rect.w}:{rect.h}:flags={flags}", "setsar=1",
                    f"crop={visible.w}:{visible.h}:{visible.x - rect.x}:{visible.y - rect.y}"))
    if enhancement and min(visible.w, visible.h) >= 3:
        # Sharpen luminance after clipping so large off-canvas areas don't incur the cost.
        filters.append(f"cas=strength={0.32 * enhancement:.4f}:planes=1")
    return ",".join(filters)


def filter_graph(media: Media, settings: Settings, encoder: str, *, ai_size: tuple[int, int] | None = None) -> str:
    width, height = settings.width, settings.height
    rect = placement(media, settings)
    visible = rect.clip(width, height)
    bit_depth = 10 if settings.codec in PROFILES else 8
    working = "yuv444p10le" if bit_depth == 10 else "yuv444p"
    overlay = "yuv444p10" if bit_depth == 10 else "yuv444"
    range_name = "pc" if full_range(media) else "tv"
    scale_color = f"in_color_matrix={matrix_name(media)}:out_color_matrix={matrix_name(media)}:out_range={range_name}"
    sw, sh = source_size(media)
    stream = f"[0:{media.index}]"
    if ai_size:
        sw, sh = max(1, round(ai_size[0] * media.sar)), ai_size[1]
        stream = "[1:v:0]"
    chain = [f"scale={sw}:{sh}:flags=lanczos:{scale_color}", f"format={working}", "setsar=1",
             *rotation_filters(media.rotation, (sw, sh))]
    chain.extend(rotation_filters(settings.rotation, rotated_size(sw, sh, media.rotation)))
    if settings.flip_h:
        chain.append("hflip")
    if settings.flip_v:
        chain.append("vflip")
    chain.append("split=2[srcbg][srcfg]" if visible else "null[srcbg]")
    parts = [stream + ",".join(chain)]
    if settings.background == "blur":
        backdrop = placement(media, settings, backdrop=True)
        sigma = blur_sigma(settings, width, height)
        brightness = (settings.brightness - 100) / 100
        # eq works in 8-bit even when the selected output codec uses 10-bit.
        adjustment = ""
        if settings.brightness != 100 or settings.saturation != 100:
            adjustment = f",eq=brightness={brightness:.4f}:saturation={settings.saturation / 100:.4f}"
        parts.append(f"[srcbg]{scaled_clip(backdrop, Rect(0, 0, width, height))},"
                     f"gblur=sigma={sigma:.4f}{adjustment},format={working}[bg]")
    else:
        y, u, v = solid_yuv(media, settings, bit_depth)
        source = (f"[srcbg]crop=1:1:0:0,pad={width}:{height}:0:0,"
                  f"lutyuv=y={y}:u={u}:v={v}")
        if settings.background in ("gradient", "image"):
            still = 2 if ai_size else 1
            parts.extend([f"{source}[base]",
                          f"[{still}:v]scale={width}:{height}:out_color_matrix={matrix_name(media)}:out_range={range_name},"
                          f"format={working},setsar=1[still]",
                          f"[base][still]overlay=format={overlay}[bg]"])
        else:
            parts.append(f"{source}[bg]")
    if visible:
        enhancement = upscale_amount(media, settings, rect) if settings.upscale == "enhanced" else 0.0
        parts.append(f"[srcfg]{scaled_clip(rect, visible, enhancement=enhancement)}[fg]")
        parts.append(f"[bg][fg]overlay={visible.x}:{visible.y}:format={overlay}:eof_action=pass[mixed]")
    else:
        parts.append("[bg]null[mixed]")
    rate = f"{settings.custom_fps:g}" if settings.fps == "custom" else FPS[settings.fps]
    fps_filter = f"fps={rate}," if rate else ""
    output_format = "yuv422p10le" if settings.codec in PROFILES else "yuv420p"
    if encoder in WINDOWS_ENCODERS:
        output_format = "nv12"
    tags = ":".join(f"{key}={value}" for key, value in color_tags(media).items())
    color = f"setparams=range={range_name}" + (f":{tags}" if tags else "")
    parts.append(f"[mixed]{fps_filter}setsar=1,format={output_format},{color}[out]")
    return ";".join(parts)


def quality_args(settings: Settings, encoder: str, source_fps: float = 30.0) -> list[str]:
    if settings.codec in PROFILES:
        return ["-profile:v", str(PROFILES[settings.codec]), "-vendor", "apl0"]
    crf = {"max": 14, "high": 18, "standard": 23, "light": 29}.get(settings.quality, settings.crf)
    if settings.quality == "custom" and settings.rate_mode == "bitrate":
        return ["-b:v", f"{settings.bitrate}k"]
    if encoder in WINDOWS_ENCODERS and settings.quality != "custom":
        rate = source_fps
        if settings.fps != "source":
            rate = float(Fraction(FPS.get(settings.fps) or settings.custom_fps))
        pixels_per_second = settings.width * settings.height * rate
        kbps = 8000 * pixels_per_second / (1920 * 1080 * 30) * 2 ** ((23 - crf) / 6)
        if settings.codec == "hevc":
            kbps *= 0.65
        return ["-b:v", f"{max(250, min(250_000, round(kbps)))}k"]
    if encoder.startswith("lib"):
        preset = ["-preset", "slow" if settings.quality == "max" else "medium"]
        return [*preset, "-crf", str(crf)]
    if encoder.endswith("_nvenc"):
        return ["-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    if encoder.endswith("_qsv"):
        return ["-global_quality", str(max(1, crf))]
    if encoder.endswith("_amf"):
        return ["-rc", "cqp", "-qp_i", str(crf), "-qp_p", str(crf)]
    if encoder.endswith("_videotoolbox"):
        return ["-q:v", str(round(100 - crf * 1.8))]
    return []


def export_command(tools: Tools, media: Media, settings: Settings, encoder: str,
                   output: Path, backdrop: Path | None = None, *, ai_size: tuple[int, int] | None = None) -> list[str]:
    validate(settings, media)
    # Both inputs to AI export share the original container's time origin, including any audio lead-in.
    origin = ["-itsoffset", f"{-media.start:.6f}"] if ai_size else ["-start_at_zero"]
    command = [tools.ffmpeg, "-hide_banner", "-nostdin", "-y", "-loglevel", "warning",
               "-filter_complex_threads", "2", "-progress", "pipe:1", "-nostats",
               "-copyts", *device_args(encoder), *origin, *file_input(media.path, clear_rotation=True)]
    if ai_size:
        command.extend([*LOCAL, "-f", "nut", "-probesize", "32", "-analyzeduration", "1", "-i", "pipe:0"])
    if backdrop:
        command.extend(file_input(backdrop))
    command.extend(["-filter_complex", filter_graph(media, settings, encoder, ai_size=ai_size), "-map", "[out]",
                    "-map_metadata", "-1", "-map_chapters", "-1",
                    "-c:v", encoder, *quality_args(settings, encoder, float(media.fps or 30)), "-fps_mode", "passthrough",
                    "-enc_time_base:v", "filter",
                    "-color_range", "pc" if full_range(media) else "tv"])
    if settings.codec == "hevc":
        command.extend(["-tag:v", "hvc1"])
    for key, value in color_tags(media).items():
        command.extend([f"-{key}", value])
    if media.audio and settings.audio != "mute":
        command.extend(["-map", "0:a?"])
        for index, track in enumerate(media.audio):
            audio = settings.audio
            if audio == "keep":
                audio = "copy" if track.codec in COPY_AUDIO[settings.container] else "aac"
            if audio == "pcm":
                audio = "pcm_s24le"
            command.extend([f"-c:a:{index}", audio])
            if audio == "aac":
                command.extend([f"-b:a:{index}", f"{min(512, max(128, track.channels * 96))}k"])
    else:
        command.append("-an")
    if settings.container == "mp4" and settings.faststart:
        command.extend(["-movflags", "+faststart"])
    command.extend(["-f", settings.container, str(output)])
    return command


def output_stem(media: Media, settings: Settings, rule: str) -> str:
    substitutions = {"name": media.path.stem, "ratio": ratio_text(settings.width, settings.height, "x"),
                     "width": str(settings.width), "height": str(settings.height)}
    stem = re.sub(r"\{(name|ratio|width|height)\}", lambda match: substitutions[match[1]], rule)
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .")
    if not stem:
        stem = media.path.stem or "video"
    if re.fullmatch(r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", stem.split(".")[0]):
        stem = "_" + stem
    return stem.encode("utf-8")[:170].decode("utf-8", errors="ignore")


class Output:
    """Encode to a private sibling and publish under an unused name."""

    def __init__(self, folder: Path, stem: str, container: str, settings: Settings):
        folder.mkdir(parents=True, exist_ok=True)
        self.desired = folder / f"{stem}.{container}"
        self.backdrop = None
        self.temp = self._temp(folder, f".{container}")
        try:
            if settings.background in ("gradient", "image"):
                self.backdrop = self._temp(folder, ".png")
                static_backdrop(settings, (settings.width, settings.height)).save(self.backdrop)
        except BaseException:
            self.cleanup()
            raise

    @staticmethod
    def _temp(folder: Path, suffix: str) -> Path:
        fd, name = mkstemp(prefix=".videoresizer-", suffix=suffix, dir=folder)
        os.close(fd)
        return Path(name)

    def publish(self) -> Path:
        if not self.temp.stat().st_size:
            raise OSError("FFmpeg produced an empty file")
        index = 1
        while True:
            target = (self.desired if index == 1 else
                      self.desired.with_stem(f"{self.desired.stem}_{index}"))
            try:
                self._publish_to(target)
                return target
            except FileExistsError:
                index += 1

    def _publish_to(self, target: Path) -> None:
        try:
            os.link(self.temp, target)
        except OSError as error:
            if error.errno not in {errno.EACCES, errno.EPERM, errno.ENOTSUP, errno.ENOSYS, errno.EXDEV}:
                raise
            # Some removable filesystems do not support hard links.
            with target.open("xb"):
                pass
            try:
                os.replace(self.temp, target)
            except OSError:
                target.unlink(missing_ok=True)
                raise

    def cleanup(self) -> None:
        for path in (self.temp, self.backdrop):
            if path:
                path.unlink(missing_ok=True)
