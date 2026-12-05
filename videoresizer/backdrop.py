"""Background colors and shared image/gradient rendering."""
from PIL import Image, ImageColor, ImageEnhance, ImageFilter, ImageOps

from .model import Settings

SOLIDS = {"black": "#000000", "white": "#ffffff", "gray": "#808080"}


def rgb(value: str) -> tuple[int, int, int]:
    try:
        return ImageColor.getrgb(value)[:3]
    except (ValueError, TypeError):
        return 0, 0, 0


def solid_color(settings: Settings) -> tuple[int, int, int]:
    return rgb(SOLIDS.get(settings.background, settings.color_a))


def static_backdrop(settings: Settings, size: tuple[int, int]) -> Image.Image:
    if settings.background == "gradient":
        start, end = rgb(settings.color_a), rgb(settings.color_b)
        ramp = Image.new("RGB", (1, 256))
        ramp.putdata([tuple(round(a + (b - a) * i / 255) for a, b in zip(start, end)) for i in range(256)])
        return ramp.resize(size, Image.Resampling.BILINEAR)
    if settings.background == "image":
        with Image.open(settings.image_path) as image:
            image = ImageOps.exif_transpose(image).convert("RGBA")
            underlay = Image.new("RGBA", image.size, (0, 0, 0, 255))
            underlay.alpha_composite(image)
            return ImageOps.fit(underlay.convert("RGB"), size, Image.Resampling.LANCZOS)
    return Image.new("RGB", size, solid_color(settings))


def blur_sigma(settings: Settings, width: int, height: int) -> float:
    return max(0.01, min(width, height) * settings.blur / 1000)


def blurred_backdrop(settings: Settings, image: Image.Image, size: tuple[int, int]) -> Image.Image:
    image = ImageOps.fit(image.convert("RGB"), size, Image.Resampling.BILINEAR)
    image = image.filter(ImageFilter.GaussianBlur(blur_sigma(settings, *size)))
    if settings.saturation != 100:
        image = ImageEnhance.Color(image).enhance(settings.saturation / 100)
    if settings.brightness != 100:
        delta = round((settings.brightness - 100) * 255 / 100)
        image = image.point([max(0, min(255, value + delta)) for value in range(256)] * 3)
    return image
