from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Artifact, Box, Result, is_text_document
from harbor.gui import support
from harbor.view import Pick

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
LABELS = {"harbor/agent": "a1", "harbor/harness": "codex", "harbor/task": "fix tests",
          "harbor/repo": "tacoda/harbor", "harbor/model": "gpt-5"}


def box(**changes):
    values = {"id": "b1", "name": "agent-fix-tests", "state": "ready", "live": True,
              "labels": LABELS}
    values.update(changes)
    return Box(**values)


def pick(agent=None, **changes):
    return Pick(box(**changes), agent)


def test_an_error_comes_first():
    assert support.status_key(pick(issue="degraded: load")) == "error"
    row = support.agent_row(pick(issue="degraded: load"), NOW)
    assert row["status"] == "error"
    assert row["issue"] == "degraded: load"


def test_working_needs_you_and_done():
    running = Agent("a1", "codex", "gpt-5", True, preview="fix tests", prompts=1)
    assert support.status_key(pick(running), NOW) == "working"

    asking = Agent("a1", "codex", "gpt-5", False, preview="fix tests", prompts=1,
                   results=())
    assert support.status_key(pick(asking), NOW) == "done"
    assert not asking.asks

    waiting = Agent("a1", "codex", "gpt-5", False, preview="fix tests", prompts=1,
                    results=(Result("Should I push?"),))
    assert support.status_key(pick(waiting), NOW) == "needs-you"
    assert support.agent_row(pick(waiting), NOW)["asks"] is True


def test_stopped_and_empty_and_base():
    idle = Agent("a1", "codex", None, False, preview="fix tests")
    assert support.status_key(pick(idle, live=False), NOW) == "done"
    assert "stopped" in support.status_text(pick(idle, live=False), NOW)

    assert support.status_key(Pick(box(labels={})), NOW) == "empty"
    assert support.status_text(Pick(box(labels={})), NOW) == "no crew"
    building = box(labels={"harbor/base": "building"})
    assert support.status_key(Pick(building), NOW) == "building"
    assert support.agent_row(Pick(building), NOW)["harness"] == "sandbox"
    assert support.agent_row(Pick(building), NOW)["task"] == "Base image"


def test_a_row_carries_what_the_sidebar_shows():
    agent = Agent("a1", "codex", "gpt-5", False, preview="fix the flaky test", prompts=2,
                  last_active=NOW - timedelta(minutes=8))
    row = support.agent_row(pick(agent, cost=1.25, stops_at=NOW + timedelta(minutes=5)), NOW)
    assert row["task"] == "fix the flaky test"
    assert row["repo"] == "tacoda/harbor"
    assert row["harness"] == "codex"
    assert row["model"] == "gpt-5"
    assert row["age"] == "8m ago"
    assert row["stopSoon"] is True
    assert row["cost"] == 1.25


def test_summary_counts_working_and_cost():
    one = pick(Agent("a1", "codex", None, True), cost=1.0)
    two = pick(Agent("a2", "codex", None, False, results=()), cost=2.0)
    assert support.summary([one, two]) == "1 working · $3.00 this month"
    assert support.summary([]) == "all quiet"


def test_results_are_newest_first():
    agent = Agent("a1", "codex", None, False, results=(
        Result("new", NOW), Result("old", NOW - timedelta(minutes=1)),
    ))
    assert [row["text"] for row in support.result_rows(pick(agent))] == ["new", "old"]
    assert support.result_rows(pick(agent))[0]["time"]


def test_a_diff_gets_colors_and_a_file_gets_syntax_colors():
    diff = support.diff_html("### repo\n+added\n-removed\n@@ hunk")
    assert "#b18cff" in diff and "#67e8f9" in diff and "#fb7185" in diff
    file = support.file_html("app.py", "def main():\n    return 1\n")
    assert "def" in file and "Menlo" in file
    assert support.human_size(1_450_000_000) == "1.4 GB"
    assert support.human_size(None) == ""


def test_artifact_rows_keep_their_index():
    items = [Artifact("diff", "harbor", "/home/user/harbor"), Artifact("image", "shot", "/tmp/a.png")]
    rows = support.artifact_rows(items)
    assert [row["index"] for row in rows] == [0, 1]
    assert rows[1]["kind"] == "image"


def test_documents_preview_as_text_or_open_in_their_app():
    text = Artifact("document", "report.md", "/home/user/report.md")
    preview = support.artifact_preview(text, "# Report\nhello")
    assert "Report" in preview["html"]
    assert preview["note"] == ""

    binary = Artifact("document", "report.pdf", "/home/user/report.pdf")
    preview = support.artifact_preview(binary, "")
    assert preview["html"] == ""
    assert "default app" in preview["note"]

    assert is_text_document("notes.md") and is_text_document("data.csv")
    assert not is_text_document("report.pdf")


def test_harbor_zone_places_each_state():
    working = support.agent_row(pick(Agent("a", "codex", None, True)))
    waiting = support.agent_row(pick(Agent("a", "codex", None, False,
                                            results=(Result("Push it?"),))))
    done = support.agent_row(pick(Agent("a", "codex", None, False)))
    error = support.agent_row(pick(Agent("a", "codex", None, False),
                                   issue="degraded"))
    stopped = support.agent_row(pick(Agent("a", "codex", None, False), live=False))
    building = support.agent_row(Pick(box(labels={"harbor/base": "building"})))
    assert support.harbor_zone(working) == "water"
    assert support.harbor_zone(waiting) == "quay"
    assert support.harbor_zone(done) == "slips"
    assert support.harbor_zone(error) == "drydock"
    assert support.harbor_zone(stopped) == "anchorage"
    assert support.harbor_zone(building) == "shipyard"


def test_harbor_rows_number_slots_within_each_zone():
    one = pick(Agent("a", "codex", None, True))
    two = pick(Agent("b", "codex", None, True))
    rows = support.harbor_rows([one, two])
    assert [row["zone"] for row in rows] == ["water", "water"]
    assert [row["slot"] for row in rows] == [0, 1]
    assert [row["count"] for row in rows] == [2, 2]
