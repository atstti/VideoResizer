"""Small Qt widget factories shared by the editor panes."""
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QComboBox, QFrame, QLabel, QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget

from .theme import icon


def label(text: str = "", role: str = "") -> QLabel:
    widget = QLabel(text)
    if role:
        widget.setProperty("role", role)
    return widget


def frame(role: str) -> QFrame:
    widget = QFrame()
    widget.setProperty("role", role)
    return widget


def column(widget: QWidget, margin: int = 0, spacing: int = 8) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return layout


def button(text: str, glyph: str = "", role: str = "") -> QPushButton:
    widget = QPushButton(text)
    if glyph:
        widget.setIcon(icon(glyph))
    if role:
        widget.setProperty("role", role)
    return widget


def tool(glyph: str, tip: str = "", checkable: bool = False) -> QToolButton:
    widget = QToolButton()
    widget.setProperty("role", "ghost")
    widget.setIcon(icon(glyph))
    widget.setIconSize(QSize(17, 17))
    widget.setToolTip(tip)
    widget.setAccessibleName(tip)
    widget.setCheckable(checkable)
    widget.setFixedSize(32, 30)
    return widget


def spin(low: int, high: int, suffix: str = "") -> QSpinBox:
    widget = QSpinBox()
    widget.setRange(low, high)
    widget.setSuffix(suffix)
    widget.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
    widget.setKeyboardTracking(False)
    widget.setAlignment(Qt.AlignmentFlag.AlignRight)
    return widget


def set_choices(widget: QComboBox, entries, current) -> None:
    widget.blockSignals(True)
    widget.clear()
    for value, title in entries:
        widget.addItem(title, value)
    index = widget.findData(current)
    widget.setCurrentIndex(index if index >= 0 else 0)
    widget.blockSignals(False)
