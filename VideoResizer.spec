# -*- mode: python ; coding: utf-8 -*-
import sys
from pathlib import Path

root = Path(SPECPATH)
mac = sys.platform == "darwin"
icon = str(root / "assets" / "VideoResizer.png")
analysis = Analysis(
    [str(root / "videoresizer" / "__main__.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "THIRD_PARTY.md"), "."), (str(root / "licenses"), "licenses")],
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
