import io
from datetime import UTC, datetime

from harbor.cli import Streams, parser
from harbor.commands import dispatch
from harbor.config import Settings
from harbor.core import Agent, Box, Result, Snapshot

T = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
WORKING = Box("bx_1", "agent-fix-the-flaky-test", "running", live=True,
              labels={"harbor/repo": "tacoda/harbor"})
ASKING = Box("bx_2", "agent-bump-textual", "archived", live=False)
DONE = Box("bx_3", "agent-write-the-adr", "ready", live=True)


class FakeBoat:
    def __init__(self):
        self.calls = []

    def boxes(self):
        return [WORKING, ASKING, DONE]

    def agent_of(self, box):
        return Agent(f"c{box.id[-1]}", "claude", None, running=box is WORKING,
                     preview=box.name.removeprefix("agent-").replace("-", " "))

    def results(self, box_id, agent_id):
        text = "Push it?" if box_id == "bx_2" else "Wrote docs/adr/0004.md."
        return [Result(text, T.replace(minute=5)), Result("First look done.", T)]  # newest first

    def events(self, box_id, agent_id, outputs=False):
        return []

    def sandbox_events(self, box_id):
        return []

    def commands(self, box_id):
        return ""

    def wait_snapshot(self, name):
        return Snapshot(name, "ready", "bx_3")

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
        return record


def run(argv, stdin="", boat=None, settings=None):
    boat = boat or FakeBoat()
    out, err = io.StringIO(), io.StringIO()
    args = parser().parse_args(argv)
    code = dispatch(args, boat, settings or Settings(),
                    Streams(out=out, err=err, stdin=io.StringIO(stdin)))
    return code, boat, out.getvalue(), err.getvalue()


def test_agents_lists_each_with_the_status_words_the_tui_uses():
    code, _, out, _ = run(["agents"])
    lines = out.splitlines()
    assert code == 0 and len(lines) == 3
    assert lines[0].startswith("● working") and "agent-fix-the-flaky-test" in lines[0]
    assert lines[1].startswith("? needs you, stopped") and "agent-bump-textual" in lines[1]
    assert lines[2].startswith("✓ done") and "tacoda/harbor" not in lines[2]


def test_an_agent_is_named_by_its_sandbox_name_id_or_a_unique_prefix():
    for name in ("agent-write-the-adr", "bx_3", "agent-wr"):
        code, boat, _, _ = run(["prompt", name, "open a PR"])
        assert code == 0 and boat.calls[-1][:2] == ("prompt", "bx_3")


def test_an_unknown_or_ambiguous_name_says_why():
    code, boat, _, err = run(["prompt", "nope", "hi"])
    assert code == 2 and "no agent matches nope" in err and boat.calls == []
    code, _, _, err = run(["prompt", "agent-", "hi"])
    assert code == 2 and "agent-fix-the-flaky-test" in err and "agent-write-the-adr" in err


def test_prompt_resumes_a_stopped_sandbox_and_reads_stdin_for_dash():
    code, boat, out, _ = run(["prompt", "agent-bump", "-"], stdin="yes, push it\n")
    assert code == 0
    assert boat.calls[0] == ("wake", "bx_2") and boat.calls[1][3] == "yes, push it"
    assert "agent-bump-textual" in out


def test_steer_and_interrupt_need_a_working_agent():
    code, boat, _, _ = run(["steer", "agent-fix", "this way"])
    assert code == 0 and boat.calls == [("steer", "bx_1", "c1", "this way")]
    code, boat, _, _ = run(["interrupt", "agent-fix"])
    assert code == 0 and boat.calls == [("interrupt", "bx_1", "c1")]
    code, boat, _, err = run(["steer", "agent-write", "this way"])
    assert code == 2 and "isn't working" in err and boat.calls == []


def test_results_show_the_newest_reply_or_all_of_them():
    _, _, out, _ = run(["results", "agent-write"])
    assert out == "Wrote docs/adr/0004.md.\n"
    _, _, out, _ = run(["results", "agent-write", "--all"])
    assert out.index("Wrote docs/adr/0004.md.") < out.index("First look done.")


def test_delete_asks_first_saves_the_logs_and_then_deletes(tmp_path, monkeypatch):
    monkeypatch.setattr("harbor.commands.LOGS", tmp_path)
    code, boat, _, err = run(["delete", "agent-write"], stdin="n\n")
    assert code == 1 and boat.calls == [] and "Kept agent-write-the-adr" in err
    code, boat, _, _ = run(["delete", "agent-write"], stdin="y\n")
    assert code == 0 and boat.calls == [("delete", "bx_3")]
    assert (tmp_path / "agent-write-the-adr" / "agent.log").exists()
    code, boat, _, _ = run(["delete", "agent-write", "--yes"])
    assert code == 0 and boat.calls == [("delete", "bx_3")]


def test_snapshot_saves_the_agents_sandbox_as_the_new_base_and_waits():
    code, boat, out, _ = run(["snapshot", "agent-write"])
    assert code == 0 and boat.calls == [("save_snapshot", "bx_3", "base")]
    assert "base is ready" in out
