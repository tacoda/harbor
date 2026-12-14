import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest

pytest.importorskip("PySide6")

from pathlib import Path

from PySide6.QtCore import QObject, QSize, QUrl
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from harbor.config import Settings
from harbor.gui.bridge import Bridge
from harbor.gui.icons import IconProvider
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
    engine.addImageProvider("icon", IconProvider(Path(__file__).parent.parent
                                                 / "src" / "harbor" / "gui" / "assets" / "icons"))
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("theme", THEME)
    engine.warnings.connect(warnings.extend)
    engine.load(QUrl.fromLocalFile(str(qml_file("Main.qml"))))
    roots = engine.rootObjects()
    assert roots
    assert not warnings, [warning.toString() for warning in warnings]
    assert roots[0].findChild(QObject, "detail") is not None
    assert roots[0].findChild(QObject, "terminal") is not None
    assert roots[0].findChild(QObject, "harborView") is not None
    assert roots[0].findChild(QObject, "zoneMenu") is not None
    provider = roots[0].findChild(QObject, "providerBox")
    model = roots[0].findChild(QObject, "modelField")
    assert provider is not None and provider.property("editable") is False
    assert model is not None and model.property("text") == ""
    del roots, engine
    bridge.shutdown()


def test_the_icon_provider_tints_a_lucide_svg(qapp):
    provider = IconProvider(Path(__file__).parent.parent / "src" / "harbor" / "gui"
                            / "assets" / "icons")
    size = QSize()
    result = provider.requestImage("plus?c=ff0000&s=16", size, QSize(16, 16))
    assert not result.isNull()
    assert result.width() >= 32


def test_an_empty_fleet_lands_on_the_empty_harbor(qapp):
    bridge = Bridge(EmptyBoat(), Settings(), autostart=False)
    bridge._fleet_loaded(bridge._load_fleet())
    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", IconProvider(
        Path(__file__).parent.parent / "src" / "harbor" / "gui" / "assets" / "icons"))
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("theme", THEME)
    engine.load(QUrl.fromLocalFile(str(qml_file("Main.qml"))))
    roots = engine.rootObjects()
    assert roots
    for _ in range(20):
        qapp.processEvents()
    assert roots[0].property("viewMode") == "harbor"
    del roots, engine
    bridge.shutdown()
