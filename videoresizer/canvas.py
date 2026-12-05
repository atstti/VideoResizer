"""Interactive video canvas in output pixel coordinates."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QTransform
from PySide6.QtWidgets import QWidget
from PIL import Image, ImageFilter
from PIL.ImageQt import ImageQt

from .backdrop import blurred_backdrop, solid_color, static_backdrop
from .model import Media, Settings, native_size, placement, upscale_amount
from .theme import icon_pixmap

ALIGN = Qt.AlignmentFlag.AlignCenter


def fit_rect(rect: QRectF, width: int, height: int) -> QRectF:
    scale = min(rect.width() / width, rect.height() / height)
    w, h = width * scale, height * scale
    return QRectF(rect.center().x() - w / 2, rect.center().y() - h / 2, w, h)


class Canvas(QWidget):
    files = Signal(list)
    open_requested = Signal()
    drag_started = Signal()
    drag_finished = Signal()
    moved = Signal(int, int)
    zoomed = Signal(int)

    def __init__(self, translate, parent=None):
        super().__init__(parent)
        self.t = translate
        self.setMinimumSize(270, 235)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.media: Media | None = None
        self.settings = Settings()
        self.frame = QImage()
        self.prepared = QImage()
        self.upscaled = QImage()
        self.upscaled_key = None
        self.original = QImage()
        self.background = QImage()
        self.frame_key = None
        self.bg_key = None
        self.stage = QRectF()
        self.image_bounds = QRectF()
        self.start_point = None
        self.start_offsets = (0, 0)
        self.compare = False
        self.guides = False
        self.safe = False
        self.border = True
        self.selected = True
        self.drop_hover = False

    def configure(self, settings: Settings, media: Media | None) -> None:
        if self.media != media:
            self.frame = QImage()
            self.selected = True
            self.frame_key = None
            self.bg_key = None
        self.settings, self.media = settings, media
        self.update()

    def set_frame(self, image: QImage) -> None:
        self.frame = image
        self.update()

    def rotate_image(self) -> None:
        if self.frame.isNull() or not self.media:
            self.prepared = self.original = QImage()
            return
        s = self.settings
        key = (self.frame.cacheKey(), self.media.rotation, s.rotation, s.flip_h, s.flip_v)
        if key != self.frame_key:
            image = self.frame
            if self.media.rotation % 360:
                image = image.transformed(QTransform().rotate(self.media.rotation), Qt.TransformationMode.SmoothTransformation)
            self.original = image
            if s.rotation:
                image = image.transformed(QTransform().rotate(s.rotation))
            if s.flip_h or s.flip_v:
                image = image.transformed(QTransform().scale(-1 if s.flip_h else 1, -1 if s.flip_v else 1))
            self.prepared, self.frame_key = image, key

    def background_image(self, bounds: QRectF) -> QImage:
        s = self.settings
        scale = min(1, max(1, bounds.width()) / s.width, 1024 / max(s.width, s.height))
        dims = max(1, round(s.width * scale)), max(1, round(s.height * scale))
        if s.background == "blur":
            scale = min(1, 450 / max(dims))
            dims = max(1, round(dims[0] * scale)), max(1, round(dims[1] * scale))
            key = (s.background, dims, self.prepared.cacheKey(), s.blur, s.saturation, s.brightness)
        else:
            key = (s.background, dims, s.image_path, s.color_a, s.color_b)
        if key != self.bg_key:
            self.bg_key = key
            self.background = QImage()
            try:
                if s.background == "blur":
                    if not self.prepared.isNull():
                        rgb = self.prepared.convertToFormat(QImage.Format.Format_RGB888)
                        image = Image.frombytes("RGB", (rgb.width(), rgb.height()), rgb.constBits(),
                                                "raw", "RGB", rgb.bytesPerLine(), 1)
                        self.background = ImageQt(blurred_backdrop(s, image, dims)).copy()
                else:
                    self.background = ImageQt(static_backdrop(s, dims)).copy()
            except (OSError, ValueError):
                pass
        return self.background

    def enhanced_foreground(self, bounds: QRectF, amount: float) -> QImage:
        # Keep the preview work bounded even when FILL places a large frame off-canvas.
        dpr = self.devicePixelRatioF()
        scale = min(dpr, 960 / max(bounds.width(), bounds.height()))
        size = max(1, round(bounds.width() * scale)), max(1, round(bounds.height() * scale))
        key = (self.prepared.cacheKey(), size, amount)
        if self.upscaled_key != key:
            source = self.prepared.convertToFormat(QImage.Format.Format_RGB888)
            image = Image.frombytes("RGB", (source.width(), source.height()), source.constBits(),
                                    "raw", "RGB", source.bytesPerLine(), 1)
            y, cb, cr = image.convert("YCbCr").split()
            y = Image.blend(y, y.filter(ImageFilter.BoxBlur(1)), 0.09 * amount)
            y = y.filter(ImageFilter.UnsharpMask(radius=1, percent=round(28 * amount), threshold=2))
            luminance = y.resize(size, Image.Resampling.LANCZOS)
            luminance = luminance.filter(ImageFilter.UnsharpMask(radius=1, percent=round(35 * amount), threshold=2))
            image = Image.merge("YCbCr", (luminance, cb.resize(size, Image.Resampling.BICUBIC),
                                         cr.resize(size, Image.Resampling.BICUBIC)))
            self.upscaled = ImageQt(image.convert("RGB")).copy()
            self.upscaled_key = key
        return self.upscaled

    def paint_composition(self, p: QPainter, stage: QRectF) -> QRectF:
        s = self.settings
        self.rotate_image()
        p.fillRect(stage, QColor(*solid_color(s)) if s.background != "blur" else QColor("#000000"))
        if s.background in ("gradient", "image", "blur"):
            if not (bg := self.background_image(stage)).isNull():
                p.drawImage(stage, bg)
        if not self.media or self.prepared.isNull():
            return QRectF()
        rect = placement(self.media, s)
        sx, sy = stage.width() / s.width, stage.height() / s.height
        bounds = QRectF(stage.x() + rect.x * sx, stage.y() + rect.y * sy, rect.w * sx, rect.h * sy)
        if stage.intersects(bounds):
            amount = upscale_amount(self.media, s, rect) if s.upscale == "enhanced" else 0.0
            foreground = self.enhanced_foreground(bounds, amount) if amount else self.prepared
            p.save()
            p.setClipRect(stage)
            p.drawImage(bounds, foreground)
            p.restore()
        return bounds

    def render_frame(self) -> QImage:
        """Render the editor composition without guides or player chrome."""
        image = QImage(QSize(self.settings.width, self.settings.height), QImage.Format.Format_RGB32)
        p = QPainter(image)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        self.paint_composition(p, QRectF(image.rect()))
        p.end()
        return image

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#10141b"))
        p.setPen(QColor("#293241"))
        for y in range(14, self.height(), 20):
            for x in range(14, self.width(), 20):
                p.drawPoint(x, y)
        zone = QRectF(self.rect()).adjusted(23, 22, -23, -35)
        if self.compare and self.media:
            left = QRectF(zone.x(), zone.y() + 18, (zone.width() - 21) / 2, zone.height() - 18)
            right = left.translated(left.width() + 21, 0)
            self.rotate_image()
            original = fit_rect(left, *native_size(self.media))
            p.fillRect(original, QColor("#06080c"))
            if not self.original.isNull():
                p.drawImage(original, self.original)
            p.setPen(QColor("#9ba8bd"))
            p.drawText(left.adjusted(0, -18, 0, -left.height()), ALIGN, self.t("original_view"))
            p.drawText(right.adjusted(0, -18, 0, -right.height()), ALIGN, self.t("output_view"))
            zone = right
        self.stage = fit_rect(zone, self.settings.width, self.settings.height)
        if self.media:
            self.image_bounds = self.paint_composition(p, self.stage)
        else:
            self.image_bounds = QRectF()
            p.fillRect(self.stage, QColor("#191f2a") if self.drop_hover else QColor("#141922"))
            stripe = QPen(QColor("#5277ad" if self.drop_hover else "#263243"), 1, Qt.PenStyle.DashLine)
            p.setPen(stripe)
            p.drawRect(self.stage)
            self.paint_empty(p)
        if self.media and self.border:
            p.setPen(QPen(QColor("#697b99"), 1))
            p.drawRect(self.stage)
        self.paint_guides(p)
        p.setFont(QFont("Monospace", 9))
        p.setPen(QColor("#8c9bb1"))
        p.drawText(QRectF(16, self.height() - 26, self.width() - 32, 17),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   f"{self.settings.width} × {self.settings.height}   ·   {self.t('output_view')}")
        p.end()

    def paint_empty(self, p: QPainter) -> None:
        center = self.stage.center()
        badge = QRectF(center.x() - 26, center.y() - 64, 52, 52)
        p.setPen(QPen(QColor("#334e78"), 1))
        p.setBrush(QColor("#1c2c47"))
        p.drawRoundedRect(badge, 13, 13)
        p.drawPixmap(QPointF(center.x() - 13, center.y() - 51), icon_pixmap("film", 26, "#80acff", 2))
        title = p.font()
        title.setPixelSize(16)
        title.setBold(True)
        p.setFont(title)
        p.setPen(QColor("#e4edfc"))
        p.drawText(QRectF(0, center.y() + 1, self.width(), 28), ALIGN, self.t("drop_title"))
        title.setPixelSize(12)
        title.setBold(False)
        p.setFont(title)
        p.setPen(QColor("#98a7bd"))
        p.drawText(QRectF(0, center.y() + 31, self.width(), 22), ALIGN, self.t("drop_hint"))

    def paint_guides(self, p: QPainter) -> None:
        stage = self.stage
        dashed = QPen(QColor(175, 200, 245, 130), 1, Qt.PenStyle.DashLine)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if self.guides:
            p.setPen(dashed)
            p.drawLine(QPointF(stage.center().x(), stage.top()), QPointF(stage.center().x(), stage.bottom()))
            p.drawLine(QPointF(stage.left(), stage.center().y()), QPointF(stage.right(), stage.center().y()))
        if self.safe:
            p.setPen(dashed)
            p.drawRect(stage.adjusted(stage.width() * .1, stage.height() * .1, -stage.width() * .1, -stage.height() * .1))
        if self.media and self.selected and not self.image_bounds.isEmpty():
            p.save()
            p.setClipRect(stage.adjusted(-4, -4, 4, 4))
            p.setPen(QPen(QColor("#6fa2ff"), 1.25))
            p.drawRect(self.image_bounds)
            p.setBrush(QColor("#d9e7ff"))
            for point in (self.image_bounds.topLeft(), self.image_bounds.topRight(),
                          self.image_bounds.bottomLeft(), self.image_bounds.bottomRight()):
                p.drawRect(QRectF(point.x() - 2.5, point.y() - 2.5, 5, 5))
            p.restore()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and any(url.isLocalFile() for url in event.mimeData().urls()):
            self.drop_hover = True
            self.update()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self.drop_hover = False
        self.update()

    def dropEvent(self, event):
        self.drop_hover = False
        self.update()
        self.files.emit([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])
        event.acceptProposedAction()

    def mousePressEvent(self, event):
        if event.button() != Qt.MouseButton.LeftButton:
            return
        if not self.media:
            self.open_requested.emit()
        elif self.stage.contains(event.position()) and self.image_bounds.contains(event.position()):
            self.start_point = event.position()
            self.start_offsets = self.settings.x, self.settings.y
            self.selected = True
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.drag_started.emit()
        else:
            self.selected = False
        self.update()

    def mouseMoveEvent(self, event):
        if self.start_point is not None:
            delta = (event.position() - self.start_point) * (self.settings.width / self.stage.width())
            self.moved.emit(round(self.start_offsets[0] + delta.x()), round(self.start_offsets[1] + delta.y()))
        elif self.media and self.stage.contains(event.position()) and self.image_bounds.contains(event.position()):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, event):
        if self.start_point is not None:
            self.start_point = None
            self.unsetCursor()
            self.drag_finished.emit()

    def wheelEvent(self, event):
        delta = event.angleDelta().y() or event.pixelDelta().y()
        if self.media and self.stage.contains(event.position()) and delta:
            self.zoomed.emit(5 if delta > 0 else -5)
            event.accept()
        else:
            event.ignore()
