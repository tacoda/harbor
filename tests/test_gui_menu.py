import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

import pytest

pytest.importorskip("PySide6")
pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="the native menu is macOS-only")

from PySide6.QtWidgets import QApplication

from harbor.config import Settings
from harbor.core import Agent, Box
from harbor.gui.bridge import Bridge
from harbor.gui.menu import build_menu


class FakeBoat:
    providers = ["codex"]

    def boxes(self):
        return [Box("b1", "agent-fix", "ready", live=True,
                    labels={"harbor/agent": "a1", "harbor/task": "fix it"})]

    def agent_of(self, box):
        return Agent("a1", "codex", None, running=True, preview="fix it", prompts=1)

    def results(self, box_id, agent_id):
        return []


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def test_the_native_menu_enables_agent_actions_when_one_is_selected(qapp):
    bridge = Bridge(FakeBoat(), Settings(), autostart=False)
    bridge._start_transcript = lambda: None
    menu = build_menu(qapp, bridge)
    try:
        assert menu is not None
        titles = [action.text() for action in menu.bar.actions()]
        assert "File" in titles and "Agent" in titles and "View" in titles
        prompt = next(action for action, _ in menu.dynamic if action.text().startswith("Prompt"))
        delete = next(action for action, _ in menu.dynamic if action.text().startswith("Delete"))
        assert not prompt.isEnabled() and not delete.isEnabled()
        bridge._fleet_loaded(bridge._load_fleet())
        assert prompt.isEnabled() and delete.isEnabled()
    finally:
        bridge.shutdown()
        menu.bar.deleteLater()
        qapp.processEvents()
