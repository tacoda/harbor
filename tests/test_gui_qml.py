import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, QUrl
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from harbor.config import Settings
from harbor.gui.bridge import Bridge
from harbor.gui.main import THEME, qml_file
from harbor.gui.terminal import TerminalItem


class EmptyBoat:
    providers = ["codex"]

    def boxes(self):
        return []

    def agent_of(self, box):
        return None

    def snapshots(self):
        return []


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance() or QApplication([])
    QQuickStyle.setStyle("Basic")
    return app


def test_the_window_loads_without_qml_warnings(qapp):
    warnings = []
    bridge = Bridge(EmptyBoat(), Settings(), autostart=False)
    qmlRegisterType(TerminalItem, "Harbor", 1, 0, "TerminalItem")
    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("theme", THEME)
    engine.warnings.connect(warnings.extend)
    engine.load(QUrl.fromLocalFile(str(qml_file("Main.qml"))))
    roots = engine.rootObjects()
    assert roots
    assert not warnings, [warning.toString() for warning in warnings]
    assert roots[0].findChild(QObject, "detail") is not None
    assert roots[0].findChild(QObject, "terminal") is not None
    del roots, engine
    bridge.shutdown()
