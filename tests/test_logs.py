from harbor.core import Agent, Box, Line
from harbor.logs import save_logs
from harbor.view import Pick


def pick(name):
    return Pick(Box("bx_1", name, "ready", live=True), Agent("c1", "codex", None, False))


class FakeBoat:
    def events(self, box_id, agent_id, outputs=False):
        assert outputs  # the saved log keeps every tool's output
        return [("e1", Line("prompt", "fix tests")), ("e2", Line("tool", "⚙ Bash · ls\n  │ a"))]

    def sandbox_events(self, box_id):
        return ["12:00:00  sandbox.ready"]

    def commands(self, box_id):
        return "12:00:01  exit 0  git status"


def test_an_agents_logs_are_saved_under_its_sandboxs_name(tmp_path):
    folder = save_logs(FakeBoat(), pick("agent-fix"), tmp_path)
    assert folder == tmp_path / "agent-fix"
    assert (folder / "agent.log").read_text() == "fix tests\n⚙ Bash · ls\n  │ a\n"
    assert (folder / "boat.log").read_text() == (
        "12:00:00  sandbox.ready\n\ncommands\n12:00:01  exit 0  git status\n")


def test_a_sandbox_name_never_escapes_the_logs_folder(tmp_path):
    folder = save_logs(FakeBoat(), pick("../../etc"), tmp_path)
    assert folder.parent == tmp_path
