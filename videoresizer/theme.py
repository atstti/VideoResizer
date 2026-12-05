"""Dark editor palette and small custom-drawn toolbar icons."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

STYLE = """
QWidget { color: #e5e9f1; font-size: 13px; }
QMainWindow, QDialog, QMenu { background: #11141a; }
QLabel[role="dim"] { color: #939eae; }
QLabel[role="metric"] { color: #a6b2c4; font-family: "Menlo", "Consolas", monospace; font-size: 12px; }
QLabel[role="title"] { color: #f0f4fa; font-size: 16px; font-weight: 700; }
QLabel[role="section"] { color: #e9edf5; font-weight: 650; }
QLabel[role="brand"] { font-size: 19px; color: #f5f7fc; font-weight: 750; }
QLabel[role="badge"] { color: #a1bcfb; background: #1c2b46; border: 1px solid #2c4168; border-radius: 5px; padding: 3px 8px; }
QFrame[role="toolbar"], QFrame[role="footer"] { background: #161a21; border: 0; }
QFrame[role="toolbar"] { border-bottom: 1px solid #2a303b; }
QFrame[role="footer"] { border-top: 1px solid #2a303b; }
QFrame[role="panel"] { background: #181c24; border: 1px solid #2a303c; border-radius: 10px; }
QFrame[role="line"] { background: #2b323f; min-height: 1px; max-height: 1px; }
QFrame[role="vline"] { background: #303744; min-width: 1px; max-width: 1px; }
QFrame[role="card"] { background: #20252f; border: 1px solid #313947; border-radius: 8px; }
QFrame[role="inset"] { background: #13171e; border: 1px solid #292f3a; border-radius: 6px; }
QScrollArea, QScrollArea > QWidget > QWidget { background: transparent; border: none; }
QTabWidget::pane { border: 0; }
QTabBar::tab { color: #a7b1c1; background: transparent; padding: 8px 13px; border-bottom: 2px solid #2b323e; }
QTabBar::tab:selected { color: #85aeff; border-bottom: 2px solid #548cff; }
QTabBar::tab:hover { color: #fff; }
QPushButton, QToolButton {
    background: #242b37; border: 1px solid #374153; border-radius: 6px;
    padding: 6px 10px; min-height: 18px; font-weight: 550;
}
QPushButton:hover, QToolButton:hover { background: #303c50; border-color: #556985; }
QPushButton:pressed, QToolButton:pressed, QToolButton:checked, QPushButton:checked { background: #263c60; border-color: #4266a4; color: #d7e5ff; }
QPushButton:disabled, QToolButton:disabled { color: #687385; background: #20242c; border-color: #2d3440; }
QPushButton[role="primary"] { background: #3678ed; border: 1px solid #5592ff; color: white; padding: 7px 15px; }
QPushButton[role="primary"]:hover { background: #4a89fb; }
QPushButton[role="primary"]:disabled { color: #a3b8e3; background: #283c63; border-color: #3b5280; }
QToolButton[role="ghost"], QPushButton[role="ghost"] { background: transparent; border-color: transparent; }
QToolButton[role="ghost"] { padding: 0; }
QToolButton[role="ghost"]:hover, QPushButton[role="ghost"]:hover { background: #30394b; }
QToolButton[role="ghost"]:checked, QPushButton[role="ghost"]:checked { background: #233656; border-color: #3b5a93; }
QLineEdit, QAbstractSpinBox, QComboBox, QPlainTextEdit {
    background: #131820; border: 1px solid #353e4e; border-radius: 5px; padding: 5px 8px;
    selection-background-color: #376ab6; min-height: 18px;
}
QLineEdit:focus, QAbstractSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #689aff; }
QComboBox::drop-down { width: 24px; border: 0; }
QComboBox::down-arrow { image: url(CHEVRON); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: #1e2633; selection-background-color: #2e4c80; border: 1px solid #465570; padding: 4px; }
QMenu { padding: 5px; border: 1px solid #3e4b60; border-radius: 6px; }
QMenu::item { padding: 6px 24px; }
QMenu::item:selected { background: #2b4675; border-radius: 4px; }
QCheckBox { spacing: 7px; }
QCheckBox::indicator { width: 14px; height: 14px; }
QCheckBox::indicator:unchecked { border: 1px solid #566378; background: #141921; border-radius: 3px; }
QCheckBox::indicator:checked { image: url(CHECK); background: #3678ed; border: 1px solid #5d95ff; border-radius: 3px; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: #333e50; }
QSlider::sub-page:horizontal { background: #538dff; border-radius: 2px; }
QSlider::handle:horizontal { width: 10px; height: 10px; margin: -4px 0; border: 1px solid #8cb5ff; border-radius: 6px; background: #508cff; }
QScrollBar:vertical { border: 0; width: 8px; margin: 3px 0; background: transparent; }
QScrollBar::handle:vertical { background: #374153; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QProgressBar { border: none; border-radius: 3px; background: #30394a; text-align: center; }
QProgressBar::chunk { background: #4c88ff; border-radius: 3px; }
QListWidget { background: #141820; border: 1px solid #2f3849; border-radius: 6px; padding: 3px; }
QListWidget::item { padding: 4px 7px; border-radius: 4px; }
QListWidget::item:selected { background: #263b5f; }
QSplitter::handle { background: transparent; }
QToolTip { color: #ecf2ff; background: #252e3e; border: 1px solid #445670; padding: 5px; }
"""


def icon_pixmap(name: str, size: int = 20, color: str = "#b9c6db", scale: int = 1) -> QPixmap:
    image = QPixmap(size * scale, size * scale)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size * scale / 24, size * scale / 24)
    pen = QPen(QColor(color), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)

    def line(*points):
        p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))

    def rect(x, y, w, h, radius=2):
        p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)

    if name == "brand":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#377cf3"))
        rect(1, 1, 22, 22, 6)
        p.setPen(QPen(QColor("#ffffff"), 1.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        line((6.2, 10), (6.2, 6.4), (10, 6.4))
        line((14, 17.6), (17.8, 17.6), (17.8, 14))
        line((9.4, 14.8), (14.8, 9.4))
    elif name == "open":
        line((3, 18), (3, 7), (9, 7), (11, 9), (20, 9))
        line((3, 18), (6, 12), (22, 12), (19, 18), (3, 18))
    elif name in ("export", "import"):
        if name == "export":
            line((12, 16), (12, 3)); line((7, 8), (12, 3), (17, 8))
        else:
            line((12, 3), (12, 15)); line((7, 10), (12, 15), (17, 10))
        line((4, 15), (4, 21), (20, 21), (20, 15))
    elif name == "check":
        line((5, 12), (10, 17), (19, 7))
    elif name == "chevron":
        line((6, 9), (12, 15), (18, 9))
    elif name == "play":
        p.setBrush(QColor(color))
        p.drawPolygon(QPolygonF([QPointF(8, 5), QPointF(19, 12), QPointF(8, 19)]))
    elif name == "pause":
        line((9, 5), (9, 19)); line((15, 5), (15, 19))
    elif name == "stop":
        rect(6, 6, 12, 12, 1)
    elif name in ("previous", "next"):
        if name == "previous":
            p.translate(24, 0); p.scale(-1, 1)
        line((17, 6), (17, 18)); line((6, 6), (14, 12), (6, 18), (6, 6))
    elif name in ("loop", "rotate"):
        p.drawArc(QRectF(5, 5, 14, 14), 25 * 16, 285 * 16)
        line((13, 16), (19, 16), (19, 21))
    elif name == "sound":
        line((3, 10), (7, 10), (11, 6), (11, 18), (7, 14), (3, 14), (3, 10))
        p.drawArc(QRectF(8, 7, 10, 10), -55 * 16, 110 * 16)
        p.drawArc(QRectF(7, 4, 16, 16), -52 * 16, 104 * 16)
    elif name == "help":
        p.drawEllipse(QRectF(4, 4, 16, 16))
        p.drawPoint(QPointF(12, 8))
        line((12, 11), (12, 16))
    elif name == "compare":
        rect(3, 5, 18, 14); line((12, 5), (12, 19))
    elif name == "guides":
        rect(5, 5, 14, 14, 1); line((12, 3), (12, 21)); line((3, 12), (21, 12))
    elif name == "safe":
        rect(3, 4, 18, 16); rect(7, 8, 10, 8, 0)
    elif name == "border":
        rect(5, 4, 14, 16, 1)
    elif name in ("undo", "redo"):
        if name == "redo":
            p.translate(24, 0); p.scale(-1, 1)
        line((4, 12), (8, 8)); line((4, 12), (8, 16))
        path = QPainterPath(QPointF(4, 12))
        path.lineTo(15, 12)
        path.cubicTo(20, 12, 20, 17, 20, 18)
        p.drawPath(path)
    elif name == "queue":
        for y in (7, 12, 17):
            line((8, y), (20, y)); p.drawPoint(QPointF(4, y))
    elif name == "settings":
        p.drawEllipse(QRectF(8, 8, 8, 8))
        for angle in range(0, 360, 45):
            p.save(); p.translate(12, 12); p.rotate(angle)
            line((0, 7), (0, 10)); p.restore()
    elif name == "add":
        line((5, 12), (19, 12)); line((12, 5), (12, 19))
    elif name == "close":
        line((6, 6), (18, 18)); line((6, 18), (18, 6))
    elif name == "film":
        rect(3, 4, 18, 16, 2); line((7, 4), (7, 20)); line((17, 4), (17, 20))
        for y in (9, 15):
            line((3, y), (7, y)); line((17, y), (21, y))
    elif name.startswith("align_"):
        direction = name[6:]
        if direction in ("top", "bottom", "middle"):
            p.translate(24, 0); p.rotate(90)
        position = {"left": 4, "right": 20, "center": 12, "top": 4, "bottom": 20, "middle": 12}[direction]
        line((position, 3), (position, 21))
        a, b = (position, position + 11) if position == 4 else (position - 11, position) if position == 20 else (5, 19)
        line((a, 8), (b, 8)); line((a + 1, 16), (b - 1, 16))
    elif name in ("flip_h", "flip_v"):
        if name == "flip_v":
            p.translate(24, 0); p.rotate(90)
        line((12, 4), (12, 20)); line((9, 7), (4, 12), (9, 17), (9, 7))
        line((15, 7), (20, 12), (15, 17), (15, 7))
    p.end()
    image.setDevicePixelRatio(scale)
    return image


def icon(name: str, color: str = "#b9c6db") -> QIcon:
    result = QIcon(icon_pixmap(name, color=color))
    result.addPixmap(icon_pixmap(name, color=color, scale=2))
    return result


def apply_theme(app, asset_dir):
    paths = {}
    for name in ("chevron", "check"):
        path = asset_dir / f"{name}.png"
        icon_pixmap(name, 16, "#e4eeff", 2).save(str(path))
        paths[name] = path.as_posix()
    app.setStyle("Fusion")
    app.setWindowIcon(icon("brand"))
    app.setStyleSheet(STYLE.replace("CHEVRON", paths["chevron"]).replace("CHECK", paths["check"]))
