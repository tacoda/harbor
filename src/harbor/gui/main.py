"""`harbor gui`: the desktop app, one window over the same Boat seam as the TUI."""

import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication, QMessageBox

from harbor.config import load

from .bridge import Bridge
from .icons import IconProvider
from .menu import build_menu
from .terminal import TerminalItem

# PLEXUS's dark slate shell, moved to blues and purples. The QML views read
# these colors through the `theme` context property.
THEME = {
    "bg": "#070911",
    "sidebar": "#06080f",
    "surface": "#0d1120",
    "surface2": "#141a2d",
    "surface3": "#1c2340",
    "border": "#2a3153",
    "borderBright": "#3b4472",
    "text": "#f7f8ff",         # white
    "dim": "#b4bad8",
    "muted": "#767ea3",
    "accent": "#8b8cf9",       # periwinkle, primary
    "accentDark": "#6d6ef0",
    "blue": "#5b9dff",
    "purple": "#b18cff",
    "violet": "#7c3aed",
    "cyan": "#67e8f9",
    "yellow": "#f6d365",       # the small warm accent: needs you, warnings, live
    "amber": "#f6d365",
    "red": "#fb7185",
    "white": "#ffffff",
    "selection": "#1a2142",
    "hover": "#12182a",
    "mono": "Menlo",
    "radius": 8,
    "sidebarWidth": 296,
}


def _augment_path() -> None:
    """GUI launches (especially a Finder bundle) get a minimal PATH: add gh's homes."""
    path = os.environ.get("PATH", "")
    for folder in ("/opt/homebrew/bin", "/usr/local/bin", str(Path.home() / ".local" / "bin")):
        if folder not in path.split(os.pathsep):
            path = f"{folder}{os.pathsep}{path}"
    os.environ["PATH"] = path


def application() -> QApplication:
    _augment_path()
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")
    app = QApplication.instance() or QApplication(sys.argv)
    QQuickStyle.setStyle("Basic")
    app.setApplicationName("Harbor")
    app.setApplicationDisplayName("Harbor")
    app.setOrganizationName("Tacoda")
    app.setApplicationVersion("0.9.0")
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    icon = Path(__file__).parent / "assets" / "harbor.svg"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    return app


def qml_file(name: str = "Main.qml") -> Path:
    return Path(__file__).parent / "qml" / name


def run_gui(settings, boat=None, exit_process: bool = False) -> int:
    """Open the window and run until it closes. `exit_process` ends without joining threads."""
    app = application()
    try:
        boat = boat or settings.connect()
    except ValueError as error:
        QMessageBox.critical(None, "Harbor", str(error))
        return 2
    qmlRegisterType(TerminalItem, "Harbor", 1, 0, "TerminalItem")
    bridge = Bridge(boat, settings)
    engine = QQmlApplicationEngine()
    icon_provider = IconProvider(Path(__file__).parent / "assets" / "icons")
    engine.addImageProvider("icon", icon_provider)
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("theme", THEME)
    engine.load(QUrl.fromLocalFile(str(qml_file())))
    if not engine.rootObjects():
        return 1
    _menu = build_menu(app, bridge)
    app.aboutToQuit.connect(bridge.shutdown)
    code = app.exec()
    bridge.shutdown()
    del engine  # the QML objects go before the bridge they read from
    sys.stdout.flush()
    sys.stderr.flush()
    if exit_process:
        os._exit(code)
    return code


def main(argv: list[str] | None = None) -> None:
    """The `harbor-gui` script: load the config, connect, and open the window."""
    application()
    try:
        settings = load()
        boat = settings.connect()
    except (ValueError, OSError) as error:
        QMessageBox.critical(None, "Harbor", str(error))
        sys.exit(2)
    code = run_gui(settings, boat, exit_process=True)
    sys.exit(code)
