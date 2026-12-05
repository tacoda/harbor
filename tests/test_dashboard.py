from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Box, Result
from harbor.dashboard import agent_row, metrics, result_rows, status
from harbor.view import Pick

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
UP = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/repo": "tacoda/harbor"})
ASLEEP = Box("b2", "agent-docs", "archived", live=False, cost=0.25)


def agent(running, reply=""):
    results = (Result(reply, NOW),) if reply else ()
    return Agent("a1", "codex", None, running=running, preview="Fix the test", results=results)


def test_metrics_count_working_waiting_and_cost():
    fleet = [Pick(Box("b1", "x", "running", live=True, cost=1.5), agent(True)),
             Pick(ASLEEP, agent(False)), Pick(Box("b3", "y", "archived", live=False))]
    assert metrics(fleet) == [("agents working", "1"), ("waiting on you", "1"),
                              ("cost this month", "$1.75")]


def test_status_says_the_most_urgent_thing():
    broken = Box("b1", "x", "error", live=False, issue="error: boom")
    soon = Box("b1", "x", "idle", live=True, stops_at=NOW + timedelta(minutes=5))
    assert status(Pick(broken, agent(True)), NOW).plain == "▲ error: boom"
    assert status(Pick(UP, agent(True)), NOW).plain == "● working"
    assert status(Pick(UP, agent(False, "Ship it?")), NOW).plain == "? asks"
    assert status(Pick(soon, agent(False, "Done.")), NOW).plain == "○ waiting  ◷ sleeps soon"
    assert status(Pick(ASLEEP, agent(False)), NOW).plain == "○ waiting, asleep"
    assert status(Pick(ASLEEP, agent(False, "Ship it?")), NOW).plain == "? asks, asleep"
    assert status(Pick(ASLEEP), NOW).plain == "■ archived, no agent"


def test_an_agent_row_shows_status_harness_task_and_repo():
    assert agent_row(Pick(UP, agent(True)), NOW).plain == (
        "● working  codex  Fix the test  tacoda/harbor")


def test_result_rows_are_newest_first():
    many = Agent("a1", "codex", None, False, results=(
        Result("first", NOW), Result("second", NOW + timedelta(minutes=1))))
    rows = result_rows(Pick(UP, many))
    assert [text for _, text in rows] == ["second", "first"]
    assert rows[0][0].plain == "12:01  second"


def test_an_agents_info_line_names_its_snapshot():
    from harbor.agent_view import info
    box = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/snapshot": "base"})
    assert "from base" in info(Pick(box, agent(True))).plain


def test_a_snapshot_row_shows_status_name_size_source_and_age():
    from harbor.core import Snapshot
    from harbor.snapshots_view import snapshot_row
    names = {"b1": "agent-tools"}
    ready = Snapshot("base", "ready", "b1", 1_300_000_000, None, NOW - timedelta(hours=2))
    failed = Snapshot("old", "failed", "gone", None, "disk full", NOW - timedelta(days=3))
    assert snapshot_row(ready, names, NOW).plain == "● ready  base  1.3 GB  from agent-tools  2h ago"
    assert snapshot_row(failed, names, NOW).plain == "▲ failed: disk full  old  from gone  3d ago"


def test_an_agents_info_line_names_its_environment():
    from harbor.agent_view import info
    box = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/environment": "tools"})
    assert "env tools" in info(Pick(box, agent(True))).plain
