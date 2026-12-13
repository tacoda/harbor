import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QMetaObject, QObject, Qt, QUrl
from PySide6.QtQml import QQmlApplicationEngine, qmlRegisterType
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from harbor.config import Settings
from harbor.core import Agent, Box
from harbor.gui.bridge import Bridge
from harbor.gui.icons import IconProvider
from harbor.gui.main import THEME, qml_file
from harbor.gui.terminal import TerminalItem


class FakeBoat:
    providers = ["prime-agent"]

    def boxes(self):
        return [Box("b1", "agent-fix", "ready", live=True,
                    labels={"harbor/agent": "a1", "harbor/task": "fix it"})]

    def agent_of(self, box):
        return Agent("a1", "prime-agent", None, running=False, preview="fix it", prompts=1)

    def results(self, box_id, agent_id):
        return []


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def focus_name(item):
    while item is not None:
        if item.objectName():
            return item.objectName()
        item = item.parentItem()
    return ""


def loaded(qapp):
    bridge = Bridge(FakeBoat(), Settings(), autostart=False)
    bridge._start_transcript = lambda: None
    bridge._save_finished = lambda fleet: None
    bridge._fleet_loaded(bridge._load_fleet())
    qmlRegisterType(TerminalItem, "Harbor", 1, 0, "TerminalItem")
    engine = QQmlApplicationEngine()
    engine.addImageProvider("icon", IconProvider(
        Path(__file__).parent.parent / "src" / "harbor" / "gui" / "assets" / "icons"))
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.rootContext().setContextProperty("theme", THEME)
    engine.load(QUrl.fromLocalFile(str(qml_file("Main.qml"))))
    return bridge, engine, engine.rootObjects()[0]


def test_escape_in_search_returns_focus_to_the_agent_list(qapp):
    bridge, engine, window = loaded(qapp)
    try:
        sidebar = window.findChild(QObject, "sidebar")
        QMetaObject.invokeMethod(sidebar, "focusSearch", Qt.DirectConnection)
        qapp.processEvents()
        assert focus_name(window.activeFocusItem()) == "searchField"
        QTest.keyClick(window, Qt.Key_Escape)
        qapp.processEvents()
        assert focus_name(window.activeFocusItem()) == "agentList"
    finally:
        del window, engine
        bridge.shutdown()


def test_closing_the_palette_returns_focus_to_the_list(qapp):
    bridge, engine, window = loaded(qapp)
    try:
        palette = window.findChild(QObject, "palette")
        QMetaObject.invokeMethod(palette, "open", Qt.DirectConnection)
        qapp.processEvents()
        QMetaObject.invokeMethod(palette, "close", Qt.DirectConnection)
        for _ in range(20):
            qapp.processEvents()
        assert focus_name(window.activeFocusItem()) == "agentList"
    finally:
        del window, engine
        bridge.shutdown()


def test_cancel_closes_a_sheet(qapp):
    bridge, engine, window = loaded(qapp)
    try:
        confirm = window.findChild(QObject, "confirmSheet")
        QMetaObject.invokeMethod(confirm, "open", Qt.DirectConnection)
        qapp.processEvents()
        assert confirm.property("opened")
        QMetaObject.invokeMethod(confirm, "cancel", Qt.DirectConnection)
        qapp.processEvents()
        assert not confirm.property("opened")
    finally:
        del window, engine
        bridge.shutdown()
