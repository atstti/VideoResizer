"""Integration checks using small, locally synthesized video fixtures."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import replace
from pathlib import Path
from subprocess import PIPE, CompletedProcess, run
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
from types import SimpleNamespace
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image, ImageChops, ImageDraw
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from videoresizer import ffmpeg, inspector, prefs
from videoresizer.ffmpeg import Output, Tools, choose_encoder, detect_encoders, export_command, hw_choices, output_stem, probe
from videoresizer.jobs import ExportRunner
from videoresizer.model import Rect, Settings, native_size, placement
from videoresizer.super_resolution import enhanced_size, run_export
from videoresizer.theme import apply_theme
from videoresizer.window import Window

TOOLS = Tools.discover()


@unittest.skipUnless(TOOLS, "FFmpeg and FFprobe are required")
class ConversionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.work = TemporaryDirectory(prefix="videoresizer-test-")
        cls.addClassCleanup(cls.work.cleanup)
        cls.root = Path(cls.work.name)
        cls.orig_preferences_path = prefs.path
        prefs.path = lambda: cls.root / "config" / "settings.json"
        cls.addClassCleanup(setattr, prefs, "path", cls.orig_preferences_path)
        apply_theme(cls.app, cls.root)
        cls.encoder_report = detect_encoders(TOOLS)
        cls.encoders = cls.encoder_report.available
        cls.path = cls.root / "素材 ファイル.mp4"
        cls.sample("96x54", "12", cls.path, audio=True)
        cls.media = probe(TOOLS, cls.path)
        chart = Image.new("RGB", (96, 54))
        draw = ImageDraw.Draw(chart)
        for box, color in (
            ((0, 0, 47, 26), (183, 40, 21)), ((48, 0, 95, 26), (29, 153, 72)),
            ((0, 27, 47, 53), (27, 50, 165)), ((48, 27, 95, 53), (192, 169, 29)),
        ):
            draw.rectangle(box, fill=color)
        chart_path = cls.root / "chart.png"
        chart.save(chart_path)
        cls.chart = cls.root / "color chart.mp4"
        cls.ffmpeg("-loop", 1, "-framerate", 12, "-i", chart_path, "-t", 1, "-threads:v", 2,
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", cls.chart)
        cls.s = Settings(width=54, height=96)

    @staticmethod
    def ffmpeg(*args):
        result = run([TOOLS.ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *map(str, args)],
                     stdout=PIPE, stderr=PIPE, timeout=90)
        if result.returncode:
            raise AssertionError(result.stderr.decode("utf-8", errors="replace"))
        return result.stdout

    @classmethod
    def sample(cls, size, rate, target, audio=False):
        sources = ["-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}"]
        if audio:
            sources += ["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-c:a", "aac"]
        cls.ffmpeg(*sources, "-t", 1, "-threads:v", 2, "-c:v", "libx264", "-pix_fmt", "yuv420p", target)

    def convert(self, name, settings=None, media=None):
        s = settings or self.s
        m = media or self.media
        output = Output(self.root, name, s.container, s)
        try:
            encoder = choose_encoder(s, self.encoders)
            result = run(export_command(TOOLS, m, s, encoder, output.temp, output.backdrop),
                         stdout=PIPE, stderr=PIPE, timeout=90)
            self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", errors="replace"))
            return output.publish()
        finally:
            output.cleanup()

    def image(self, path):
        media = probe(TOOLS, path)
        pixels = self.ffmpeg("-i", path, "-map", "0:v:0", "-frames:v", 1, "-threads:v", 1,
                             "-pix_fmt", "rgb24", "-f", "rawvideo", "-")
        return Image.frombytes("RGB", (media.width, media.height), pixels)

    def assertion_pixel(self, image, position, expected, delta=6):
        for value, target in zip(image.getpixel(position), expected, strict=True):
            self.assertAlmostEqual(value, target, delta=delta)

    def frame_times(self, path):
        result = run([TOOLS.ffprobe, "-v", "error", "-select_streams", "v:0", "-show_frames",
                      "-show_entries", "frame=best_effort_timestamp_time", "-of", "json", str(path)],
                     check=True, stdout=PIPE)
        return [float(frame["best_effort_timestamp_time"]) for frame in json.loads(result.stdout)["frames"]]

    def test_fit_fill_and_vertical_to_horizontal(self):
        fit = self.convert("fit")
        self.assertEqual(placement(self.media, self.s), Rect(0, 33, 54, 30))
        self.assertion_pixel(self.image(fit), (0, 0), (0, 0, 0))
        info = probe(TOOLS, fit)
        self.assertEqual((info.width, info.height, info.audio[0].codec), (54, 96, "aac"))
        self.assertAlmostEqual(info.duration, self.media.duration, delta=.09)
        s = replace(self.s, mode="fill")
        self.assertEqual(placement(self.media, s), Rect(-59, 0, 171, 96))
        result = self.image(self.convert("fill", s))
        self.assertTrue(any(max(result.getpixel((x, 0))) > 40 for x in range(54)))
        landscape = self.convert("landscape", replace(self.s, width=96, height=54), info)
        self.assertEqual(self.image(landscape).size, (96, 54))
        self.assertion_pixel(self.image(landscape), (0, 0), (0, 0, 0))

    def test_scale_offset_and_backgrounds(self):
        for bg, color in (("black", (0, 0, 0)), ("white", (255, 255, 255)), ("color", (50, 98, 168))):
            s = replace(self.s, zoom_x=200, zoom_y=45, x=9, y=-11, lock_scale=False,
                        background=bg, color_a="#3262a8")
            self.assertEqual(placement(self.media, s), Rect(-18, 30, 108, 14))
            p = self.convert(f"position_{bg}", s)
            result = self.image(p)
            self.assertion_pixel(result, (0, 0), color)
            self.assertTrue(any(max(result.getpixel((x, 32))) > 80 for x in range(54)))
            shifted = self.convert(f"outside_{bg}", replace(s, x=1000))
            self.assertion_pixel(self.image(shifted), (27, 48), color)

    def test_enhanced_upscaling(self):
        settings = replace(self.s, width=384, height=216, upscale="enhanced")
        regular = self.convert("regular_upscale", replace(settings, upscale="off"))
        enhanced = self.convert("enhanced_upscale", settings)
        info = probe(TOOLS, enhanced)
        self.assertEqual((info.width, info.height, info.codec), (384, 216, "h264"))
        self.assertEqual([track.codec for track in info.audio], ["aac"])
        self.assertAlmostEqual(info.duration, self.media.duration, delta=0.05)
        self.assertIsNotNone(ImageChops.difference(self.image(regular), self.image(enhanced)).getbbox())

        for inactive in (replace(settings, width=48, height=28),
                         replace(settings, mode="original"), replace(settings, x=1000)):
            self.assertEqual(ffmpeg.filter_graph(self.media, inactive, "libx264"),
                             ffmpeg.filter_graph(self.media, replace(inactive, upscale="off"), "libx264"))

        if "prores_ks" in self.encoders:
            mov = self.convert("enhanced_prores", replace(settings, container="mov", codec="prores"))
            self.assertEqual(probe(TOOLS, mov).pixel_format, "yuv422p10le")

    def test_ai_upscaling_preserves_delayed_video_and_audio(self):
        self.assertEqual(Settings.load({"upscale": True}).upscale, "enhanced")
        self.assertEqual(Settings.load({"upscale": "ai"}).upscale, "ai")
        input_video = self.root / "small variable ai.mp4"
        self.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=64x36:rate=8:duration=1",
                    "-vf", "select=not(eq(mod(n\\,3)\\,1))", "-fps_mode", "passthrough",
                    "-c:v", "libx264", "-threads:v", 2, input_video)
        source = self.root / "AI 遅延.mp4"
        self.ffmpeg("-itsoffset", "0.25", "-i", input_video, "-f", "lavfi", "-i", "sine=duration=1.25",
                    "-c:v", "copy", "-c:a", "aac", source)
        media = probe(TOOLS, source)
        settings = replace(self.s, width=144, height=288, rotation=90, upscale="ai", background="gradient")
        regular = self.convert("regular_ai_comparison", replace(settings, upscale="enhanced"), media)

        runner = ExportRunner(TOOLS)
        finished = []
        runner.completed.connect(lambda *args: finished.append(args))
        choices = hw_choices("h264", self.encoders)
        active = replace(settings, hardware=True, encoder=choices[0]) if choices else settings
        runner.start(media, active, self.encoders, self.root, "enhanced_ai")
        self.wait_until(lambda: bool(finished), timeout=45)
        state, output, log, _ = finished.pop()
        self.assertEqual(state, "done", log)
        info = probe(TOOLS, output)
        self.assertEqual((info.width, info.height, info.audio[0].codec), (144, 288, "aac"))
        self.assertEqual(self.frame_times(output), self.frame_times(regular))
        self.assertGreater(self.frame_times(output)[0], 0)
        self.assertIsNotNone(ImageChops.difference(self.image(regular), self.image(output)).getbbox())

        runner.start(media, settings, self.encoders, self.root, "cancelled_ai")
        runner.cancel()
        self.wait_until(lambda: bool(finished), timeout=20)
        self.assertEqual(finished[0][0], "cancelled")
        self.assertFalse((self.root / "cancelled_ai.mp4").exists())
        self.assertFalse(list(self.root.glob(".videoresizer-*")))

        size = enhanced_size(media, settings)
        command = export_command(TOOLS, media, replace(settings, background="black"), "invalid_encoder",
                                 self.root / "ai_encoder_error.mp4", ai_size=size)
        code, diagnostic = run_export(TOOLS, media, command, size, Event(), lambda _: None)
        self.assertNotEqual(code, 0)
        self.assertIn("invalid_encoder", diagnostic)

    def test_gradient_image_and_blur(self):
        settings = replace(self.s, color_a="#243852", color_b="#407fc2", background="gradient")
        result = self.image(self.convert("gradient", settings))
        self.assertion_pixel(result, (0, 2), (36, 56, 82))
        self.assertion_pixel(result, (0, 93), (64, 127, 194))
        still = self.root / "背景 image.png"
        Image.new("RGB", (55, 77), (22, 126, 91)).save(still)
        settings = replace(settings, background="image", image_path=str(still))
        self.assertion_pixel(self.image(self.convert("image", settings)), (0, 0), (22, 126, 91))
        settings = replace(settings, background="blur", saturation=0, brightness=95)
        blurred = self.image(self.convert("blur", settings))
        self.assertGreater(blurred.getpixel((20, 0))[0], 18)
        self.assertAlmostEqual(*blurred.getpixel((20, 0))[:2], delta=4)

    def test_display_matrix_rotation_and_anamorphic(self):
        rotated = self.root / "90° mobile.mov"
        self.ffmpeg("-display_rotation", 90, "-i", self.chart, "-map", "0:v:0", "-c", "copy", rotated)
        m = probe(TOOLS, rotated)
        self.assertEqual(m.rotation, -90)
        self.assertEqual(native_size(m), (54, 96))
        rotated_output = self.convert("rotated", media=m)
        self.assertEqual(probe(TOOLS, rotated_output).rotation, 0)
        expected = self.image(self.chart).transpose(Image.Transpose.ROTATE_90)
        result = self.image(rotated_output)
        for point in ((13, 24), (40, 24), (13, 72), (40, 72)):
            self.assertion_pixel(result, point, expected.getpixel(point), delta=8)
        anamorphic = self.root / "anamorphic.mp4"
        self.ffmpeg("-i", self.path, "-an", "-vf", "setsar=3/2", "-c:v", "libx264", anamorphic)
        m = probe(TOOLS, anamorphic)
        self.assertEqual(native_size(m), (144, 54))
        output = self.convert("squared", replace(self.s, width=144, height=54), m)
        self.assertEqual(probe(TOOLS, output).sar, 1)
        self.assertEqual(self.image(output).size, (144, 54))

    def test_variable_frame_rate(self):
        source = self.root / "variable.mp4"
        self.ffmpeg("-i", self.path, "-an", "-vf", "select=not(eq(mod(n\\,4)\\,1))",
                    "-fps_mode", "passthrough", "-enc_time_base:v", "filter", "-c:v", "libx264", source)
        m = probe(TOOLS, source)
        output = self.convert("variable_out", media=m)

        self.assertEqual(self.frame_times(source), self.frame_times(output))
        self.assertNotEqual(m.fps, self.media.fps)
        self.assertFalse(probe(TOOLS, output).audio)
        converted = self.convert("variable_cfr", replace(self.s, fps="60"), m)
        self.assertEqual(probe(TOOLS, converted).fps, 60)
        enhanced = self.convert("variable_upscale", replace(self.s, width=384, height=216, upscale="enhanced"), m)
        self.assertEqual(self.frame_times(source), self.frame_times(enhanced))

    def test_multiple_audio_and_color_tags(self):
        source = self.root / "multiple.mkv"
        self.ffmpeg("-i", self.path, "-f", "lavfi", "-i", "sine=frequency=730:duration=1",
                    "-map", "0:v", "-map", "0:a", "-map", "1:a", "-c:v", "libx264",
                    "-vf", "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709",
                    "-c:a:0", "aac", "-c:a:1", "pcm_s16le", source)
        m = probe(TOOLS, source)
        self.assertEqual(len(m.audio), 2)
        out = probe(TOOLS, self.convert("multi_out", media=m))
        self.assertEqual([track.codec for track in out.audio], ["aac", "aac"])
        self.assertEqual((out.colorspace, out.primaries, out.transfer), ("bt709", "bt709", "bt709"))
        self.assertAlmostEqual(out.duration, m.duration, delta=.15)
        self.assertFalse(probe(TOOLS, self.convert("mute", replace(self.s, audio="mute"), m)).audio)

    def test_4k_and_codecs(self):
        source = self.root / "4k.mp4"
        self.ffmpeg("-f", "lavfi", "-i", "color=gray:s=3840x2160:r=8", "-frames:v", 2,
                    "-threads:v", 2, "-preset", "ultrafast", "-c:v", "libx264", source)
        m = probe(TOOLS, source)
        self.assertEqual((m.width, m.height), (3840, 2160))
        out = self.convert("4k-out", replace(self.s, width=2160, height=3840), m)
        encoded = probe(TOOLS, out)
        self.assertEqual((encoded.width, encoded.height), (2160, 3840))
        if "libx265" in self.encoders:
            hevc = self.convert("hevc", replace(self.s, codec="hevc", fps="24"))
            self.assertEqual(probe(TOOLS, hevc).codec, "hevc")
        if "prores_ks" in self.encoders:
            for profile in ("proxy", "lt", "prores", "hq"):
                mov = self.convert(profile, replace(self.s, container="mov", codec=profile, audio="pcm"))
                info = probe(TOOLS, mov)
                self.assertEqual((info.codec, info.pixel_format, info.audio[0].codec), ("prores", "yuv422p10le", "pcm_s24le"))

    def test_windows_probe_and_checkbox_with_nvenc(self):
        commands = []

        def run_probe(command, **kwargs):
            commands.append(command)
            if "-encoders" in command:
                return CompletedProcess(command, 0, " V....D h264_nvenc\n V....D h264_qsv\n V....D libx264\n", "")
            encoder = command[command.index("-c:v") + 1]
            if encoder.endswith("_nvenc"):
                return CompletedProcess(command, 1, "", "NVIDIA driver must be 551.76 or newer")
            return CompletedProcess(command, 0, "", "")

        with patch.dict(ffmpeg.HW_SUFFIXES, {sys.platform: ("nvenc", "qsv")}), patch.object(ffmpeg.subprocess, "run", run_probe):
            report = detect_encoders(TOOLS)
        self.assertIn("h264_nvenc", report.compiled)
        self.assertNotIn("h264_nvenc", report.available)
        self.assertIn("551.76", report.errors["h264_nvenc"])
        self.assertIn("h264_qsv", report.available)
        nvenc = next(cmd for cmd in commands if "h264_nvenc" in cmd)
        self.assertIn("testsrc2=size=640x384:rate=30", nvenc)
        self.assertIn("nv12", nvenc)
        self.assertIn("-b:v", nvenc)

        # A failed sample probe must leave a compiled NVENC selectable for a real export.
        with patch.object(ffmpeg, "sys", SimpleNamespace(platform="win32")), patch.object(inspector, "sys", SimpleNamespace(platform="win32")):
            editor = inspector.Inspector(lambda key: key)
            self.addCleanup(editor.close)
            settings = replace(self.s, hardware=True, encoder="h264_nvenc")
            editor.configure(settings, self.media, report)
            self.assertEqual(choose_encoder(settings, report.compiled), "h264_nvenc")
            self.assertTrue(editor.controls["hardware"].isEnabled())
            self.assertTrue(editor.controls["encoder"].isEnabled())
            self.assertEqual(report.choices("h264"), ("h264_qsv", "h264_nvenc"))
            self.assertIn("hw_any", " ".join(next(cmd for cmd in commands if "h264_qsv" in cmd)))

    def test_windows_hardware_export_arguments(self):
        settings = replace(self.s, width=1920, height=1080, fps="30", upscale="enhanced")
        output = self.root / "encoder-args.mp4"
        nvenc = export_command(TOOLS, self.media, settings, "h264_nvenc", output)
        software = export_command(TOOLS, self.media, settings, "libx264", output)
        apple = export_command(TOOLS, self.media, settings, "h264_videotoolbox", output)
        nvenc_filters = nvenc[nvenc.index("-filter_complex") + 1]
        self.assertIn("format=nv12", nvenc_filters)
        self.assertIn("deblock=", nvenc_filters)
        self.assertIn("-b:v", nvenc)
        self.assertIn("format=yuv420p", software[software.index("-filter_complex") + 1])
        self.assertIn("-crf", software)
        self.assertIn("-q:v", apple)
        self.assertIn("format=yuv420p", apple[apple.index("-filter_complex") + 1])

    def test_hardware_export_on_available_devices(self):
        if os.environ.get("VIDEORESIZER_TEST_BUNDLED_ENCODERS") == "1":
            required = {f"{codec}_{backend}" for codec in ("h264", "hevc")
                        for backend in ffmpeg.HW_SUFFIXES.get(sys.platform, ())}
            self.assertLessEqual(required, self.encoder_report.compiled)
        codecs = {encoder: codec for codec in ("h264", "hevc") for encoder in hw_choices(codec, self.encoders)}
        if not codecs:
            details = "; ".join(f"{backend}: {detail}" for backend, detail in self.encoder_report.errors.items())
            self.skipTest(details or "No usable hardware encoder")
        for encoder, codec in codecs.items():
            with self.subTest(encoder=encoder):
                settings = replace(self.s, width=640, height=384, fps="30", audio="mute",
                                   upscale="enhanced", hardware=True, codec=codec, encoder=encoder)
                media = probe(TOOLS, self.convert(encoder, settings))
                self.assertEqual((media.width, media.height, media.codec), (640, 384, codec))

    def test_cancellation_failure_and_collision(self):
        original = self.path.read_bytes()
        stem = output_stem(self.media, self.s, "{name}")
        distinct = self.convert(stem)
        self.assertEqual(distinct.stem, stem + "_2")
        self.assertEqual(self.path.read_bytes(), original)
        self.assertNotEqual(self.convert(stem), distinct)
        reports = []
        runner = ExportRunner(TOOLS)
        runner.completed.connect(lambda *args: reports.append(args))
        large = replace(self.s, width=2160, height=3840)
        runner.start(self.media, large, self.encoders, self.root, "cancel_me")
        self.wait_until(lambda: runner.process is not None and runner.process.processId() > 0)
        runner.cancel()
        self.wait_until(lambda: bool(reports))
        self.assertEqual(reports.pop()[0], "cancelled")
        self.assertFalse((self.root / "cancel_me.mp4").exists())
        runner.tools = Tools(TOOLS.ffprobe, TOOLS.ffprobe)
        runner.start(self.media, self.s, self.encoders, self.root, "fail_me")
        self.wait_until(lambda: bool(reports))
        report = reports.pop()
        self.assertEqual(report[0], "failed")
        self.assertTrue(report[2])
        self.assertFalse((self.root / "fail_me.mp4").exists())
        self.assertFalse(list(self.root.glob(".videoresizer-*")))
        with self.assertRaisesRegex(ValueError, "hdr_block"):
            self.convert("hdr", media=replace(self.media, transfer="smpte2084"))
        with self.assertRaisesRegex(ValueError, "size_even"):
            self.convert("odd", replace(self.s, width=53))

    def wait_until(self, predicate, timeout=10):
        start = monotonic()
        while not predicate() and monotonic() - start < timeout:
            QTest.qWait(15)
        self.assertTrue(predicate(), "Timed out waiting for the Qt operation")

    def test_preview_equivalence_and_ui_export(self):
        window = Window()
        window.show()
        self.addCleanup(QTest.qWait, 200)
        self.addCleanup(window.close)
        window.add_files([str(self.chart)])
        self.wait_until(lambda: window.media is not None and not window.canvas.frame.isNull())
        self.wait_until(lambda: window.encoders is not None)
        window.commit(replace(self.s, rotation=90, flip_h=True, x=6, y=-7, mode="fill", zoom_x=72, zoom_y=72,
                              background="color", color_a="#3262a8"))
        window.folder = str(self.root)
        window.rule = "ui_preview_output"
        window.refresh_editor()
        QTest.mouseClick(window.export, Qt.MouseButton.LeftButton)
        self.wait_until(lambda: window.selected.job_status in ("done", "failed"))
        self.assertEqual(window.selected.job_status, "done", window.selected.log)
        qt_image = window.canvas.render_frame()
        result = self.image(window.selected.result)
        for pixel in ((1, 0), (12, 3), (8, 15), (41, 22), (11, 53), (43, 60), (43, 90), (0, 90)):
            self.assertion_pixel(result, pixel, qt_image.pixelColor(*pixel).getRgb()[:3], delta=10)
        window.commit(replace(window.settings, background="blur"))
        sample = window.canvas.render_frame().pixelColor(0, 0)
        self.assertGreater(max(sample.getRgb()[:3]), 15)
        window.playback.step(1)
        self.wait_until(lambda: window.playback.current > 0)
        window.playback.toggle()
        last = window.playback.current
        self.wait_until(lambda: window.playback.current > last)
        window.playback.toggle()
        window.playback.stop_playback()
        window.playback.seek(500)
        self.assertEqual(window.playback.current, 500)
        window.restore(False)
        self.assertEqual(window.settings.background, "color")
        window.restore(False)
        self.assertEqual(window.settings, Settings())
        window.restore(True)
        self.assertEqual(window.settings.rotation, 90)
        window.set_language("en")
        self.assertEqual(window.export.text(), "Export")
        window.set_individual(True)
        self.assertEqual(window.selected.settings.rotation, 90)
        window.commit(replace(self.s, width=384, height=216))
        regular = window.canvas.render_frame()
        upscale = window.inspector.controls["upscale"]
        upscale.setCurrentIndex(upscale.findData("enhanced"))
        self.assertEqual(window.settings.upscale, "enhanced")
        self.assertIn("384 × 216", window.inspector.upscale_status.text())
        self.assertNotEqual(window.canvas.render_frame(), regular)


if __name__ == "__main__":
    unittest.main()
