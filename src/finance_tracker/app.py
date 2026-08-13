from __future__ import annotations

import os
import stat
import sys
from pathlib import Path

from PySide6.QtCore import QLibraryInfo
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from .database import Database
from .ui.main_window import MainWindow
from .ui.styles import APP_STYLE


def repair_hidden_qt_plugins() -> None:
    """Undo a macOS flag that can make a pip-installed Qt runtime invisible."""
    if sys.platform != "darwin":
        return
    hidden_flag = getattr(stat, "UF_HIDDEN", 0)
    if not hidden_flag:
        return
    plugin_root = Path(
        QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)
    )
    pyside_root = plugin_root.parent.parent
    for plugin_path in (pyside_root, *pyside_root.rglob("*")):
        flags = plugin_path.stat().st_flags
        if flags & hidden_flag:
            os.chflags(plugin_path, flags & ~hidden_flag)


def database_path() -> Path:
    override = os.environ.get("FINANCE_TRACKER_DB")
    if override:
        return Path(override).expanduser()
    project_root = Path(__file__).resolve().parents[2]
    return project_root / "finance_tracker.db"


def main() -> int:
    repair_hidden_qt_plugins()
    app = QApplication(sys.argv)
    app.setOrganizationName("Local Apps")
    app.setApplicationName("Finance Tracker")
    app.setStyle("Fusion")
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#0B1420"))
    palette.setColor(QPalette.ColorRole.WindowText, QColor("#E8EFF7"))
    palette.setColor(QPalette.ColorRole.Base, QColor("#0D1825"))
    palette.setColor(QPalette.ColorRole.Text, QColor("#E8EFF7"))
    app.setPalette(palette)
    app.setStyleSheet(APP_STYLE)

    database = Database(database_path())
    print(f"Finance Tracker database: {database.path}", flush=True)
    window = MainWindow(database)
    window.show()
    result = app.exec()
    database.close()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
