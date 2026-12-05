"""Canvas, background and export controls."""
from __future__ import annotations

from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import sys

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog,
                               QFormLayout, QHBoxLayout, QLineEdit, QScrollArea, QSlider, QTabWidget, QWidget)

from .ffmpeg import EncoderReport, encoder_label, hw_choices
from .i18n import CODEC_LABELS
from .model import (BACKGROUNDS, CODECS, COPY_AUDIO, FPS, MODES, PROFILES, RATIOS, RESOLUTIONS, Media,
                    UPSCALE_MODES, Settings, ai_eligible, native_size, placement, ratio_text, round_px, upscale_amount)
from .widgets import button, column, frame, label, set_choices, spin, tool


class Inspector(QWidget):
    changed = Signal(Settings)
    begin_gesture = Signal()
    end_gesture = Signal()
    folder_requested = Signal()
    naming_changed = Signal(str)
    encoder_details_requested = Signal()

    def __init__(self, translate, parent=None):
        super().__init__(parent)
        self.t = translate
        self.settings = Settings()
        self.media = None
        self.encoders = None
        self.syncing = False
        self.bindings = []
        self.controls = {}
        self.rows = {}
        self.combos = {}
        self.chips = {}
        self.setMinimumWidth(306)
        self.setMaximumWidth(460)
        root = column(self, 0, 0)
        heading = QHBoxLayout()
        heading.setContentsMargins(15, 12, 15, 5)
        heading.addWidget(self.text("inspector", "title"))
        heading.addStretch()
        root.addLayout(heading)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.tabBar().setDrawBase(False)
        root.addWidget(self.tabs, 1)
        self.build_canvas(self.tab())
        self.build_background(self.tab())
        self.build_output(self.tab())
        self.retranslate()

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

    def retranslate(self):
        for widget, method, key in self.bindings:
            getattr(widget, method)(self.t(key))
        for i, key in enumerate(("canvas", "background", "format")):
            self.tabs.setTabText(i, self.t(key))
        self.configure(self.settings, self.media, self.encoders)

    def tab(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        layout = column(body, 12, 10)
        scroll.setWidget(body)
        self.tabs.addTab(scroll, "")
        return layout

    def group(self, root, title):
        card = frame("card")
        layout = column(card, 11, 8)
        layout.addWidget(self.text(title, "section"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        form.setSpacing(8)
        layout.addLayout(form)
        root.addWidget(card)
        return form

    def row(self, form, key, widget, caption=None):
        if caption or key:
            caption_label = self.text(caption or key, "dim")
            form.addRow(caption_label, widget)
            self.rows[key] = (caption_label, widget)
        else:
            form.addRow(widget)

    def pair(self, *children):
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        for child in children:
            layout.addWidget(child)
        return widget

    def combo(self, form, key, options, callback=None, caption=None):
        widget = QComboBox()
        widget.setMinimumContentsLength(9)
        widget.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        widget.currentIndexChanged.connect(lambda: self.edit_combo(key, widget, callback))
        self.controls[key] = widget
        self.combos[key] = options
        self.row(form, key, widget, caption)
        return widget

    def edit_combo(self, key, widget, callback):
        if not self.syncing and widget.currentData() is not None:
            if callback:
                callback(widget.currentData())
            else:
                self.update_settings(**{key: widget.currentData()})

    def number(self, key, low, high, suffix="", callback=None):
        widget = spin(low, high, suffix)
        widget.valueChanged.connect(callback or (lambda value: self.update_settings(**{key: value})))
        self.controls[key] = widget
        return widget

    def check(self, key, caption):
        widget = QCheckBox(self.t(caption))
        widget.toggled.connect(lambda value: self.update_settings(
            **({key: value, "zoom_y": self.settings.zoom_x} if key == "lock_scale" and value else {key: value})))
        self.controls[key] = widget
        self.bindings.append((widget, "setText", caption))
        return widget

    def slider(self, form, key, caption, low, high, suffix="%", callback=None):
        numeric = self.number(key, low, high, suffix, callback)
        numeric.setFixedWidth(65)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(low, high)
        slider.setAccessibleName(self.t(caption))
        slider.sliderPressed.connect(self.begin_gesture.emit)
        slider.sliderReleased.connect(self.end_gesture.emit)
        slider.valueChanged.connect(callback or (lambda value: self.update_settings(**{key: value})))
        self.controls[key + "_slider"] = slider
        self.row(form, key, self.pair(slider, numeric), caption)

    def build_canvas(self, root):
        form = self.group(root, "canvas")
        for value in ("9:16", "16:9", "1:1"):
            chip = button(value)
            chip.setCheckable(True)
            chip.clicked.connect(lambda checked, ratio=value: self.set_ratio(ratio))
            self.chips[value] = chip
        self.row(form, "", self.pair(*self.chips.values()))
        self.combo(form, "ratio", [(item, item) for item in RATIOS], self.set_ratio)
        self.combo(form, "resolution", [(f"{w}x{h}", f"{w} × {h}") for w, h in RESOLUTIONS] +
                   [("custom", "custom")], self.set_resolution)
        self.row(form, "", self.pair(self.text("width", "dim"), self.number("width", 2, 8192, " px", self.set_width),
                                     self.text("height", "dim"), self.number("height", 2, 8192, " px", self.set_height)))
        self.row(form, "", self.check("lock_canvas", "lock_ratio"))
        self.combo(form, "upscale", [(value, f"upscale_{value}") for value in UPSCALE_MODES], caption="upscale")
        self.upscale_status = label("", "dim")
        self.upscale_status.setWordWrap(True)
        self.row(form, "", self.upscale_status)

        form = self.group(root, "placement")
        self.combo(form, "mode", [(key, key) for key in MODES], self.set_mode)
        self.slider(form, "zoom_x", "zoom", 10, 500, callback=lambda v: self.set_zoom(v, "x"))
        self.slider(form, "zoom_y", "height", 10, 500, callback=lambda v: self.set_zoom(v, "y"))
        self.row(form, "", self.check("lock_scale", "lock_scale"))
        self.row(form, "position", self.pair(label("X", "metric"),
                                             self.number("x", -65536, 65536, " px", lambda x: self.move(x=x)),
                                             label("Y", "metric"),
                                             self.number("y", -65536, 65536, " px", lambda y: self.move(y=y))))
        directions = ("left", "center", "right", "top", "middle", "bottom")
        self.row(form, "align", self.pair(*(self.glyph(key, lambda checked, k=key: self.align(k), f"align_{key}") for key in directions)))
        self.controls["flip_h"] = self.glyph("flip_h", lambda checked: self.update_settings(flip_h=checked), checkable=True)
        self.controls["flip_v"] = self.glyph("flip_v", lambda checked: self.update_settings(flip_v=checked), checkable=True)
        self.row(form, "transform", self.pair(self.glyph("rotate", lambda: self.update_settings(rotation=(self.settings.rotation + 90) % 360)),
                                              self.controls["flip_h"], self.controls["flip_v"]))
        self.row(form, "", self.action("reset", self.reset, "undo", "ghost"))
        root.addStretch()

    def build_background(self, root):
        form = self.group(root, "background")
        self.combo(form, "background", [(key, key) for key in BACKGROUNDS], caption="background_mode")
        for key in ("color_a", "color_b"):
            widget = button("")
            widget.clicked.connect(lambda checked, k=key: self.pick_color(k))
            self.controls[key] = widget
            self.row(form, key, widget)
        self.image_name = label("", "dim")
        self.image_name.setWordWrap(True)
        self.row(form, "image_path", self.action("choose_image", self.pick_image, "open"), "image")
        form.addRow(self.image_name)
        self.slider(form, "blur", "blur_level", 1, 100)
        self.slider(form, "brightness", "brightness", 0, 200)
        self.slider(form, "saturation", "saturation", 0, 200)
        root.addStretch()

    def build_output(self, root):
        form = self.group(root, "format")
        self.combo(form, "container", [("mp4", "MP4"), ("mov", "MOV")], self.set_container)
        self.combo(form, "codec", [], self.set_codec)
        self.combo(form, "fps", [(key, key) for key in (*FPS, "custom")], caption="frame_rate")
        fps = QDoubleSpinBox()
        fps.setRange(1, 240)
        fps.setDecimals(3)
        fps.setButtonSymbols(QDoubleSpinBox.ButtonSymbols.NoButtons)
        fps.setKeyboardTracking(False)
        fps.setSuffix(" fps")
        fps.valueChanged.connect(lambda value: self.update_settings(custom_fps=value))
        self.controls["custom_fps"] = fps
        self.row(form, "custom_fps", fps, "custom")
        self.combo(form, "quality", [(key, key) for key in ("max", "high", "standard", "light", "custom")])
        self.combo(form, "rate_mode", [("crf", "CRF / QP"), ("bitrate", "bitrate")])
        self.row(form, "crf", self.number("crf", 0, 51), "custom")
        self.row(form, "bitrate", self.number("bitrate", 100, 250000, " kb/s"))
        self.combo(form, "audio", [])
        self.row(form, "", self.check("hardware", "hardware"))
        self.combo(form, "encoder", [], caption="hardware")
        self.row(form, "", self.check("faststart", "faststart"))
        self.encoding_hint = label("", "dim")
        self.encoding_hint.setWordWrap(True)
        self.row(form, "", self.encoding_hint)
        self.encoder_details = self.action("encoder_details", lambda: self.encoder_details_requested.emit(), "help", "ghost")
        self.row(form, "", self.encoder_details)

        form = self.group(root, "destination")
        self.folder_name = label("", "dim")
        self.folder_name.setWordWrap(True)
        self.row(form, "", self.folder_name)
        self.row(form, "", self.action("folder", self.folder_requested.emit, "open"))
        self.naming = QLineEdit()
        self.naming.textChanged.connect(self.naming_changed.emit)
        self.row(form, "naming", self.naming)
        hint = self.text("naming_help", "dim")
        hint.setWordWrap(True)
        self.row(form, "", hint)
        root.addStretch()

    def configure(self, settings: Settings, media: Media | None, encoders: EncoderReport | None):
        self.settings, self.media, self.encoders = settings, media, encoders
        self.syncing = True
        s = settings
        choices = encoders.choices(s.codec) if encoders else ()
        for key, options in self.combos.items():
            current = getattr(s, key, None)
            if key == "ratio" and media:
                options = [(value, f"{self.t('source')} · {ratio_text(*native_size(media))}" if value == "source" else title)
                           for value, title in options]
            if key == "resolution":
                current = f"{s.width}x{s.height}" if (s.width, s.height) in RESOLUTIONS else "custom"
            if key == "codec":
                options = [(value, CODEC_LABELS[value]) for value in CODECS
                           if value not in PROFILES or s.container == "mov"]
            if key == "audio":
                options = [("keep", "keep"), ("aac", "AAC"), ("mute", "mute")]
                can_copy = not media or all(track.codec in COPY_AUDIO[s.container] for track in media.audio)
                if can_copy or s.audio == "copy":
                    options.insert(1, ("copy", "copy"))
                if s.container == "mov":
                    options.insert(-1, ("pcm", "PCM 24-bit"))
            if key == "encoder":
                options = [("auto", "auto"), *((value, encoder_label(value)) for value in choices)]
                if s.encoder != "auto" and s.encoder not in choices:
                    options.append((s.encoder, encoder_label(s.encoder)))
            translated = [(value, self.t(title)) for value, title in options]
            combo = self.controls[key]
            previous = [(combo.itemData(i), combo.itemText(i)) for i in range(combo.count())]
            if previous != translated or combo.currentData() != current:
                set_choices(combo, translated, current)
            if key == "audio" and (index := combo.findData("copy")) >= 0:
                combo.model().item(index).setEnabled(can_copy)
            if key == "encoder":
                for i in range(1, combo.count()):
                    combo.model().item(i).setEnabled(combo.itemData(i) in choices)
            if key == "codec" and encoders is not None:
                for i in range(combo.count()):
                    value = combo.itemData(i)
                    software = {"h264": "libx264", "hevc": "libx265"}.get(value, "prores_ks")
                    combo.model().item(i).setEnabled(software in encoders.compiled or bool(encoders.choices(value)))
        for key, widget in self.controls.items():
            if key in self.combos or key in ("color_a", "color_b"):
                continue
            value = getattr(s, key.removesuffix("_slider"))
            if hasattr(widget, "setChecked"):
                widget.setChecked(value)
            elif widget.value() != value:
                widget.setValue(value)
        for value, chip in self.chips.items():
            chip.setChecked(value == s.ratio)
        self.visibility("zoom_y", not s.lock_scale)
        for key, enabled in {
            "color_a": s.background in ("color", "gradient"),
            "color_b": s.background == "gradient", "image_path": s.background == "image",
            "blur": s.background == "blur",
            "brightness": s.background == "blur", "saturation": s.background == "blur",
            "custom_fps": s.fps == "custom", "rate_mode": s.quality == "custom" and s.codec not in PROFILES,
            "crf": s.quality == "custom" and s.rate_mode == "crf" and s.codec not in PROFILES,
            "bitrate": s.quality == "custom" and s.rate_mode == "bitrate" and s.codec not in PROFILES,
            "encoder": s.hardware and bool(choices),
        }.items():
            self.visibility(key, enabled)
        for key in ("color_a", "color_b"):
            color = QColor(getattr(s, key))
            if not color.isValid():
                color = QColor("#000000")
            widget = self.controls[key]
            color_text = color.name().upper()
            widget.setText(color_text)
            widget.setStyleSheet(f"background-color: {color_text}; color: {'#141922' if color.lightness() > 150 else '#ffffff'};")
        self.image_name.setText(Path(s.image_path).name if s.image_path else self.t("no_image"))
        self.image_name.setVisible(s.background == "image")
        self.controls["upscale"].setToolTip(self.t("upscale_hint"))
        upscale_status = ""
        if s.upscale != "off" and media:
            rect = placement(media, s)
            if rect.clip(s.width, s.height) and upscale_amount(media, s, rect):
                if s.upscale == "ai":
                    upscale_status = self.t("upscale_ai_export" if ai_eligible(media) else "upscale_ai_limit")
                else:
                    upscale_status = self.t("upscale_active").format(width=rect.w, height=rect.h)
            else:
                upscale_status = self.t("upscale_idle")
        self.upscale_status.setText(upscale_status)
        self.upscale_status.setVisible(bool(upscale_status))
        self.controls["hardware"].setEnabled(s.hardware or (bool(choices) and s.codec not in PROFILES))
        self.controls["faststart"].setEnabled(s.container == "mp4")
        self.controls["quality"].setEnabled(s.codec not in PROFILES)
        hint = ""
        if not choices:
            hint = "detecting" if encoders is None else "availability"
        elif sys.platform == "win32":
            verified = hw_choices(s.codec, encoders.available)
            if not verified or (s.hardware and s.encoder != "auto" and s.encoder not in verified):
                hint = "hardware_try_on_export"
        if s.codec in PROFILES:
            hint = "prores_software" if sys.platform == "win32" else ""
        self.encoding_hint.setText(self.t(hint))
        self.encoding_hint.setVisible(bool(hint))
        self.encoder_details.setVisible(sys.platform == "win32" and encoders is not None)
        self.syncing = False

    def visibility(self, key, visible):
        for widget in self.rows[key]:
            widget.setVisible(visible)

    def update_settings(self, **changes):
        if not self.syncing:
            self.changed.emit(replace(self.settings, **changes))

    def set_ratio(self, ratio):
        if ratio == "custom" or ratio == "source" and not self.media:
            self.update_settings(ratio=ratio)
            return
        if ratio == "source":
            width, height = native_size(self.media)
            if max(width, height) > 8192:
                scale = 8192 / max(width, height)
                width, height = max(2, round_px(width * scale)), max(2, round_px(height * scale))
        else:
            matching = next(((w, h) for w, h in RESOLUTIONS if ratio_text(w, h) == ratio), None)
            if matching:
                width, height = matching
            else:
                fraction = Fraction(ratio.replace(":", "/"))
                rw, rh = fraction.numerator * 2, fraction.denominator * 2
                count = max(1, min(round_px(self.settings.width / rw), 8192 // max(rw, rh)))
                width, height = rw * count, rh * count
        self.update_settings(ratio=ratio, width=width, height=height)

    def set_resolution(self, key):
        if key == "custom":
            self.controls["width"].setFocus()
            self.controls["width"].selectAll()
            return
        w, h = map(int, key.split("x"))
        ratio = ratio_text(w, h)
        self.update_settings(width=w, height=h, ratio=ratio if ratio in RATIOS else "custom")

    def fixed_ratio(self):
        s = self.settings
        if s.ratio in ("source", "custom"):
            return Fraction(*native_size(self.media)) if s.ratio == "source" and self.media else Fraction(s.width, s.height)
        return Fraction(s.ratio.replace(":", "/"))

    def set_width(self, width):
        s = self.settings
        height = s.height
        if s.lock_canvas:
            ratio = self.fixed_ratio()
            height = max(2, round_px(width / ratio / 2) * 2)
            if height > 8192:
                height = 8192
                width = max(2, round_px(height * ratio / 2) * 2)
        self.update_settings(width=width, height=height, ratio=s.ratio if s.lock_canvas else "custom")

    def set_height(self, height):
        s = self.settings
        width = s.width
        if s.lock_canvas:
            ratio = self.fixed_ratio()
            width = max(2, round_px(height * ratio / 2) * 2)
            if width > 8192:
                width = 8192
                height = max(2, round_px(width / ratio / 2) * 2)
        self.update_settings(width=width, height=height, ratio=s.ratio if s.lock_canvas else "custom")

    def set_mode(self, mode):
        s = self.settings
        if mode == "manual":
            self.update_settings(mode=mode, manual_base=s.mode if s.mode != "manual" else s.manual_base)
        else:
            self.update_settings(mode=mode, manual_base=mode, zoom_x=100, zoom_y=100, x=0, y=0)

    def set_zoom(self, zoom, axis):
        s = self.settings
        if self.syncing:
            return
        if s.lock_scale:
            self.update_settings(zoom_x=zoom, zoom_y=zoom)
        else:
            self.update_settings(**{"zoom_" + axis: zoom})

    def move(self, x=None, y=None):
        s = self.settings
        self.update_settings(x=s.x if x is None else max(-65536, min(65536, x)),
                             y=s.y if y is None else max(-65536, min(65536, y)))

    def align(self, direction):
        if not self.media:
            return
        s = self.settings
        rect = placement(self.media, replace(s, x=0, y=0))
        x = {"left": -rect.x, "center": 0, "right": s.width - rect.w - rect.x}.get(direction)
        y = {"top": -rect.y, "middle": 0, "bottom": s.height - rect.h - rect.y}.get(direction)
        self.move(x=x, y=y)

    def reset(self):
        self.update_settings(mode="fit", manual_base="fit", zoom_x=100, zoom_y=100,
                             x=0, y=0, rotation=0, flip_h=False, flip_v=False, lock_scale=True)

    def set_container(self, value):
        s = self.settings
        blocked = s.audio == "pcm" and value == "mp4" or (
            s.audio == "copy" and self.media and any(track.codec not in COPY_AUDIO[value] for track in self.media.audio))
        self.update_settings(container=value, codec="h264" if value == "mp4" and s.codec in PROFILES else s.codec,
                             audio="keep" if blocked else s.audio)

    def set_codec(self, value):
        choices = self.encoders.choices(value) if self.encoders else ()
        self.update_settings(codec=value, encoder="auto", hardware=self.settings.hardware and bool(choices))

    def pick_color(self, key):
        result = QColorDialog.getColor(QColor(getattr(self.settings, key)), self, self.t(key))
        if result.isValid():
            self.update_settings(**{key: result.name()})

    def pick_image(self):
        result, _ = QFileDialog.getOpenFileName(self, self.t("choose_image"), "",
                                               f"{self.t('image_filter')} (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if result:
            self.update_settings(image_path=result)
