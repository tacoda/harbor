import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

from datetime import UTC, datetime

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from harbor.config import Settings
from harbor.core import Agent, Artifact, Box, Line, Result, Snapshot
from harbor.gui.bridge import Bridge
from harbor.gui.models import TranscriptModel

NOW = datetime.now(UTC)
LABELS = {"harbor/agent": "a1", "harbor/harness": "codex", "harbor/task": "fix tests",
          "harbor/repo": "tacoda/harbor", "harbor/model": "gpt-5"}


class FakeBoat:
    providers = ["claude", "codex", "pi"]

    def __init__(self):
        self.calls = []

    def boxes(self):
        return [Box("b1", "agent-fix-tests", "ready", live=True, cost=1.0, labels=LABELS),
                Box("b2", "agent-docs", "archived", live=False, cost=2.0,
                    labels={**LABELS, "harbor/agent": "a2", "harbor/task": "write docs",
                            "harbor/repo": "tacoda/docs"})]

    def agent_of(self, box):
        if box.id == "b1":
            return Agent("a1", "codex", "gpt-5", running=True, preview="fix tests", prompts=1)
        return Agent("a2", "claude", None, running=False, preview="write docs", prompts=1,
                     results=(Result("Should I update the docs?"),))

    def results(self, box_id, agent_id):
        if agent_id == "a1":
            return [Result("Done", NOW)]
        return [Result("Should I update the docs?", NOW)]

    def events(self, box_id, agent_id, outputs=False):
        return [("e1", Line("prompt", "fix tests")), ("e2", Line("response", "done"))]

    def follow(self, box_id, agent_id, outputs=False):
        return iter(())

    def sandbox_events(self, box_id):
        return []

    def commands(self, box_id):
        return ""

    def snapshots(self):
        return [Snapshot("base", "ready")]

    def artifacts(self, box_id):
        return [Artifact("diff", "harbor", "/home/user/harbor")]

    def diff(self, box_id, ref):
        return "### harbor\n+added"

    def read_text(self, box_id, path):
        return "print('hi')"

    def download(self, box_id, path):
        return b"png"

    def wake(self, box_id):
        self.calls.append(("wake", box_id))

    def delete(self, box_id):
        self.calls.append(("delete", box_id))


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def temp_paths(tmp_path, monkeypatch):
    monkeypatch.setattr("harbor.gui.bridge.LOGS", tmp_path / "logs")
    monkeypatch.setattr("harbor.gui.bridge.DOWNLOADS", tmp_path / "downloads")


@pytest.fixture
def bridge(qapp):
    boat = FakeBoat()
    app = Bridge(boat, Settings(), autostart=False)
    app._start_transcript = lambda: None
    yield app, boat
    app.shutdown()


def test_the_fleet_selects_the_first_agent(bridge):
    bridge, _ = bridge
    bridge._fleet_loaded(bridge._load_fleet())
    assert bridge.agentCount == 2
    assert bridge.agentIndex("b2") == 1
    assert bridge.selectedId == "b1"
    assert bridge.selected["task"] == "fix tests"
    assert bridge.selected["status"] == "working"
    assert bridge.selected["cost"] == 1.0
    assert [row["title"] for row in bridge.agentChoices] == ["fix tests", "write docs"]
    assert bridge.summary == "1 working · $3.00 this month"


def test_selecting_the_other_agent_updates_the_details(bridge):
    bridge, _ = bridge
    bridge._fleet_loaded(bridge._load_fleet())
    bridge.selectAgent("b2")
    assert bridge.selectedId == "b2"
    assert bridge.selected["status"] == "needs-you"
    assert bridge.selected["live"] is False
    assert "stopped" in bridge.selected["statusText"]
    assert bridge.results[0]["text"] == "Should I update the docs?"


def test_search_filters_the_model(bridge):
    bridge, _ = bridge
    bridge._fleet_loaded(bridge._load_fleet())
    bridge.setSearch("docs")
    assert bridge.agentCount == 1
    assert bridge.agentChoices[0]["boxId"] == "b2"
    bridge.clearSearch()
    assert bridge.agentCount == 2


def test_start_agent_checks_the_input_before_any_call(bridge):
    bridge, _ = bridge
    assert bridge.startAgent("", "codex", "", "", "") == "Write a prompt first."
    assert bridge.startAgent("", "", "", "do it", "") == "Choose a provider."
    assert "owner/name" in bridge.startAgent("nope", "codex", "", "do it", "")


def test_transcript_text_comes_from_the_model(bridge):
    bridge, _ = bridge
    bridge._transcript.reset_rows([("e1", "prompt", "hello"), ("e2", "response", "world")])
    assert bridge.transcriptText() == "hello\nworld"


def test_loading_a_diff_reads_it_through_the_boat_seam(bridge):
    bridge, _ = bridge
    bridge._fleet_loaded(bridge._load_fleet())
    preview = bridge._load_artifact("b1", Artifact("diff", "harbor", "/home/user/harbor"))
    assert "added" in preview["text"]
    assert "#67e8f9" in preview["html"]


def test_the_transcript_model_updates_words_and_replaces_the_streamed_copy():
    model = TranscriptModel()
    model.reset_rows([("e1", "prompt", "hello")])
    model.apply([("msg:1", "response", "Lo", ()), ("msg:1", "response", "Looking", ())])
    assert [row["text"] for row in model.rows] == ["hello", "Looking"]
    model.apply([("e2", "response", "Looking at it", ("msg:1",))])
    assert [row["key"] for row in model.rows] == ["e1", "e2"]
    assert model.text() == "hello\nLooking at it"
