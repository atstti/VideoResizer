# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, copy_metadata

root = Path(SPECPATH)
mac = sys.platform == "darwin"
icon = str(root / "assets" / "VideoResizer.png")
tools = root / "bin"
suffix = ".exe" if sys.platform == "win32" else ""
ffmpeg_tools = [(str(tools / (name + suffix)), "bin") for name in ("ffmpeg", "ffprobe")]
if not all(Path(path).is_file() for path, _ in ffmpeg_tools):
    ffmpeg_tools = []
notices = tools / "FFmpeg-Licenses"
ffmpeg_notices = [(str(notices), "FFmpeg-Licenses")] if ffmpeg_tools and notices.is_dir() else []
runtime_package = "onnxruntime-directml" if sys.platform == "win32" else "onnxruntime"
ai_notices = [*copy_metadata("av"), *copy_metadata("numpy"), *copy_metadata(runtime_package),
              *collect_data_files("onnxruntime", includes=["LICENSE", "ThirdPartyNotices.txt"])]
analysis = Analysis(
    [str(root / "videoresizer" / "__main__.py")],
    pathex=[str(root)],
    binaries=ffmpeg_tools,
    datas=[(str(root / "THIRD_PARTY.md"), "."), (str(root / "licenses"), "licenses"), *ffmpeg_notices,
           (str(root / "assets" / "realesr-general-x4v3.onnx"), "assets"), *ai_notices],
    hiddenimports=[],
    excludes=["PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtPdf"],
    noarchive=False,
)
archive = PYZ(analysis.pure)
executable = EXE(
    archive,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="VideoResizer",
    console=False,
    icon=icon,
    target_arch="arm64" if mac else None,
    upx=False,
)
distribution = COLLECT(
    executable,
    analysis.binaries,
    analysis.datas,
    name="VideoResizer",
    upx=False,
)
if mac:
    app = BUNDLE(
        distribution,
        name="VideoResizer.app",
        icon=icon,
        bundle_identifier="com.atstti.videoresizer",
        info_plist={"NSHighResolutionCapable": True},
    )
