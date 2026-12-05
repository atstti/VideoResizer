"""Media metadata, editor settings and shared pixel geometry."""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from fractions import Fraction
from math import ceil, gcd, isfinite
from pathlib import Path
from typing import Any

VIDEO_EXTENSIONS = frozenset("mp4 mov mkv avi webm m4v mxf ts mpeg mpg mts m2ts".split())
RATIOS = ("9:16", "16:9", "1:1", "4:5", "4:3", "3:4", "3:2", "2:3", "21:9", "source", "custom")
RESOLUTIONS = (
    (1080, 1920), (720, 1280), (1920, 1080), (1280, 720), (3840, 2160),
    (2160, 3840), (1080, 1080), (1080, 1350), (1080, 1440), (1440, 1080),
)
FPS = {"source": "", "23.976": "24000/1001", "24": "24", "25": "25",
       "29.97": "30000/1001", "30": "30", "50": "50", "59.94": "60000/1001", "60": "60"}
CODECS = ("h264", "hevc", "proxy", "lt", "prores", "hq")
PROFILES = {"proxy": 0, "lt": 1, "prores": 2, "hq": 3}
MODES = ("fit", "fill", "stretch", "original", "manual")
UPSCALE_MODES = ("off", "enhanced", "ai")
BACKGROUNDS = ("black", "white", "gray", "color", "gradient", "image", "blur")
COPY_AUDIO = {
    "mp4": {"aac", "mp3", "ac3", "eac3", "alac"},
    "mov": {"aac", "mp3", "ac3", "alac", "pcm_s16le", "pcm_s24le", "pcm_s32le", "pcm_f32le"},
}


def fraction(value: Any, default: Fraction = Fraction(0)) -> Fraction:
    try:
        return Fraction(str(value).replace(":", "/"))
    except (ValueError, ZeroDivisionError):
        return default


def number(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
        return parsed if isfinite(parsed) else default
    except (ValueError, TypeError):
        return default


@dataclass(frozen=True)
class AudioTrack:
    codec: str
    channels: int


@dataclass(frozen=True)
class Media:
    path: Path
    index: int
    width: int
    height: int
    sar: Fraction
    dar: Fraction
    fps: Fraction
    duration: float
    codec: str
    audio: tuple[AudioTrack, ...]
    bitrate: int
    size: int
    rotation: float                       # clockwise, from FFprobe's display matrix
    colorspace: str
    primaries: str
    transfer: str
    color_range: str
    pixel_format: str
    start: float = 0.0
    hdr_side_data: bool = False

    @property
    def hdr(self) -> bool:
        return self.hdr_side_data or self.transfer in {"smpte2084", "arib-std-b67"}

    @classmethod
    def from_probe(cls, path: Path, data: dict) -> Media:
        streams = data.get("streams", [])
        video = next((s for s in streams if s.get("codec_type") == "video"
                      and not s.get("disposition", {}).get("attached_pic")), None)
        if video is None or not video.get("width") or not video.get("height"):
            raise ValueError("no_video")
        fmt = data.get("format", {})
        side = next((s for s in video.get("side_data_list", []) if "rotation" in s), {})
        rotation = -number(side["rotation"]) if side else number(video.get("tags", {}).get("rotate"))
        w, h = int(video["width"]), int(video["height"])
        sar = fraction(video.get("sample_aspect_ratio"), Fraction(1)) or Fraction(1)
        if sar < 0:
            sar = Fraction(1)
        hdr_metadata = ("mastering display", "dovi configuration", "hdr dynamic metadata", "dolby vision")
        hdr_side_data = any(
            any(kind in item.get("side_data_type", "").lower() for kind in hdr_metadata)
            for item in video.get("side_data_list", [])
        )
        return cls(
            path, int(video["index"]), w, h, sar,
            fraction(video.get("display_aspect_ratio")) or Fraction(w, h) * sar,
            fraction(video.get("avg_frame_rate")) or fraction(video.get("r_frame_rate")),
            number(video.get("duration")) or number(fmt.get("duration")),
            video.get("codec_name", "—"),
            tuple(AudioTrack(s.get("codec_name", "—"), int(s.get("channels") or 0))
                  for s in streams if s.get("codec_type") == "audio"),
            int(number(fmt.get("bit_rate") or video.get("bit_rate"))),
            int(number(fmt.get("size"))) or path.stat().st_size,
            rotation, video.get("color_space", ""), video.get("color_primaries", ""),
            video.get("color_transfer", ""), video.get("color_range", ""), video.get("pix_fmt", ""),
            number(fmt.get("start_time")), hdr_side_data,
        )


@dataclass(frozen=True)
class Settings:
    width: int = 1080
    height: int = 1920
    ratio: str = "9:16"
    lock_canvas: bool = True
    mode: str = "fit"
    manual_base: str = "fit"
    zoom_x: int = 100
    zoom_y: int = 100
    lock_scale: bool = True
    upscale: str = "off"
    x: int = 0
    y: int = 0
    rotation: int = 0
    flip_h: bool = False
    flip_v: bool = False
    background: str = "black"
    color_a: str = "#192638"
    color_b: str = "#325083"
    image_path: str = ""
    blur: int = 32
    brightness: int = 85
    saturation: int = 100
    container: str = "mp4"
    codec: str = "h264"
    fps: str = "source"
    custom_fps: float = 30.0
    quality: str = "high"
    rate_mode: str = "crf"
    bitrate: int = 8000
    crf: int = 20
    audio: str = "keep"
    hardware: bool = False
    encoder: str = "auto"
    faststart: bool = True

    @classmethod
    def load(cls, data: object) -> Settings:
        if not isinstance(data, dict):
            return cls()
        if type(data.get("upscale")) is bool:
            data = {**data, "upscale": "enhanced" if data["upscale"] else "off"}
        default = cls()
        values = {}
        for field in fields(cls):
            original = getattr(default, field.name)
            value = data.get(field.name, original)
            if type(value) is type(original) or (type(original) is float and type(value) is int):
                values[field.name] = value
        choices = {
            "ratio": RATIOS, "mode": MODES, "manual_base": MODES[:-1], "upscale": UPSCALE_MODES,
            "background": BACKGROUNDS, "container": ("mp4", "mov"), "codec": CODECS,
            "fps": (*FPS, "custom"), "quality": ("max", "high", "standard", "light", "custom"),
            "rate_mode": ("crf", "bitrate"), "audio": ("keep", "copy", "aac", "pcm", "mute"),
        }
        for key, options in choices.items():
            if values.get(key) not in options:
                values.pop(key, None)
        bounds = {"width": (2, 8192), "height": (2, 8192), "zoom_x": (10, 500),
                  "zoom_y": (10, 500), "custom_fps": (1, 240), "bitrate": (100, 250000),
                  "crf": (0, 51), "blur": (1, 100), "brightness": (0, 200),
                  "saturation": (0, 200), "x": (-65536, 65536), "y": (-65536, 65536)}
        for key, (low, high) in bounds.items():
            if key in values:
                value = values[key]
                values[key] = min(high, max(low, value)) if isfinite(value) else getattr(default, key)
        values["rotation"] = round(values.get("rotation", 0) / 90) * 90 % 360
        return cls(**values)

    def as_json(self) -> dict:
        return asdict(self)


def round_px(value: float) -> int:
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def ratio_text(width: int, height: int, sep: str = ":") -> str:
    divisor = gcd(width, height)
    w, h = width // divisor, height // divisor
    if (w, h) == (7, 3):
        w, h = 21, 9
    return f"{w}{sep}{h}"


def source_size(media: Media, square_pixels: bool = True) -> tuple[int, int]:
    return (max(1, round_px(media.width * media.sar)) if square_pixels else media.width, media.height)


def rotated_size(width: int, height: int, angle: float) -> tuple[int, int]:
    from math import cos, radians, sin

    a = angle % 360
    if a in (0, 180):
        return width, height
    if a in (90, 270):
        return height, width
    r = radians(a)
    return ceil(abs(width * cos(r)) + abs(height * sin(r))), ceil(abs(width * sin(r)) + abs(height * cos(r)))


def native_size(media: Media) -> tuple[int, int]:
    return rotated_size(*source_size(media), media.rotation)


@dataclass(frozen=True)
class Rect:
    x: int
    y: int
    w: int
    h: int

    def clip(self, width: int, height: int) -> Rect | None:
        x, y = max(0, self.x), max(0, self.y)
        right, bottom = min(width, self.x + self.w), min(height, self.y + self.h)
        return Rect(x, y, right - x, bottom - y) if right > x and bottom > y else None


def placement(media: Media, settings: Settings, *, backdrop: bool = False) -> Rect:
    width, height = settings.width, settings.height
    sw, sh = rotated_size(*native_size(media), settings.rotation)
    mode = "fill" if backdrop else settings.manual_base if settings.mode == "manual" else settings.mode
    if mode == "stretch":
        base_w, base_h = width, height
    else:
        factors = (width / sw, height / sh)
        scale = min(factors) if mode == "fit" else max(factors) if mode == "fill" else 1
        base_w, base_h = sw * scale, sh * scale
    zx, zy = (1, 1) if backdrop else (settings.zoom_x / 100, settings.zoom_y / 100)
    w, h = max(1, round_px(base_w * zx)), max(1, round_px(base_h * zy))
    x, y = (0, 0) if backdrop else (settings.x, settings.y)
    return Rect((width - w) // 2 + x, (height - h) // 2 + y, w, h)


def upscale_amount(media: Media, settings: Settings, rect: Rect) -> float:
    """Use the placed video size after rotation and pixel-aspect correction."""
    if settings.upscale == "off" or min(rect.w, rect.h) < 3:
        return 0.0
    width, height = rotated_size(*native_size(media), settings.rotation)
    if min(width, height) < 8:
        return 0.0
    factor = max(rect.w / width, rect.h / height)
    return min(1.0, max(0.0, (factor - 1.0) / 1.5))


def ai_eligible(media: Media) -> bool:
    return media.width * media.height <= 1280 * 720 and max(media.width, media.height) <= 1920


def use_ai_upscale(media: Media, settings: Settings) -> bool:
    if settings.upscale != "ai":
        return False
    rect = placement(media, settings)
    return bool(rect.clip(settings.width, settings.height) and upscale_amount(media, settings, rect))


def validate(settings: Settings, media: Media) -> None:
    if not (2 <= settings.width <= 8192 and 2 <= settings.height <= 8192):
        raise ValueError("size_limits")
    if settings.width % 2 or settings.height % 2:
        raise ValueError("size_even")
    if settings.codec in PROFILES and settings.container != "mov":
        raise ValueError("incompatible")
    if settings.audio == "pcm" and settings.container != "mov":
        raise ValueError("incompatible")
    if settings.audio == "copy" and any(track.codec not in COPY_AUDIO[settings.container] for track in media.audio):
        raise ValueError("audio_incompatible")
    if settings.background == "image" and not Path(settings.image_path).is_file():
        raise ValueError("missing_image")
    if media.hdr:
        raise ValueError("hdr_block")
    rect = placement(media, settings)
    if rect.clip(settings.width, settings.height) and max(rect.w, rect.h) > 32768:
        raise ValueError("scale_limits")
