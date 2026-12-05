"""JSON preferences with atomic replacement."""
import json
from pathlib import Path

from PySide6.QtCore import QIODevice, QSaveFile, QStandardPaths


def path() -> Path:
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppConfigLocation)) / "settings.json"


def read() -> dict:
    try:
        result = json.loads(path().read_text(encoding="utf-8"))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def write(data: dict) -> None:
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    file = QSaveFile(str(target))
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    if not file.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError(file.errorString())
    if file.write(payload) != len(payload) or not file.commit():
        raise OSError(file.errorString())
