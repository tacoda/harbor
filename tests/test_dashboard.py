from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Box, Result
from harbor.dashboard import agent_row, agents_title, inbox_title, result_rows, status
from harbor.view import Pick

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)
UP = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/repo": "tacoda/harbor"})
ASLEEP = Box("b2", "agent-docs", "archived", live=False, cost=0.25)


def agent(running, reply=""):
    results = (Result(reply, NOW),) if reply else ()
    return Agent("a1", "codex", None, running=running, preview="Fix the test", results=results)


def test_the_panel_titles_carry_the_numbers():
    fleet = [Pick(Box("b1", "x", "running", live=True, cost=1.5), agent(True)),
             Pick(ASLEEP, agent(False)), Pick(Box("b3", "y", "archived", live=False))]
    assert agents_title(fleet) == "Agents · 1 working · $1.75 this month · n starts one"
    assert agents_title([]) == "Agents · 0 working · n starts one"  # no cost data, no cost
    assert inbox_title(2) == "Inbox · 2 · p prompt · x dismiss · Enter opens"


def test_status_says_the_most_urgent_thing():
    broken = Box("b1", "x", "error", live=False, issue="error: boom")
    soon = Box("b1", "x", "idle", live=True, stops_at=NOW + timedelta(minutes=5))
    assert status(Pick(broken, agent(True)), NOW).plain == "▲ error: boom"
    assert status(Pick(UP, agent(True)), NOW).plain == "● working"
    assert status(Pick(UP, agent(False, "Ship it?")), NOW).plain == "? asks"
    assert status(Pick(soon, agent(False, "Done.")), NOW).plain == "○ waiting  ◷ auto-stop soon"
    assert status(Pick(ASLEEP, agent(False)), NOW).plain == "○ waiting, stopped"
    assert status(Pick(ASLEEP, agent(False, "Ship it?")), NOW).plain == "? asks, stopped"
    assert status(Pick(ASLEEP), NOW).plain == "■ stopped, no agent"


def test_an_agent_row_shows_status_harness_task_and_repo():
    assert agent_row(Pick(UP, agent(True)), NOW).plain == (
        "● working  codex\nFix the test  tacoda/harbor")


def test_result_rows_are_newest_first():
    many = Agent("a1", "codex", None, False, results=(
        Result("first", NOW), Result("second", NOW + timedelta(minutes=1))))
    rows = result_rows(Pick(UP, many))
    assert [text for _, text in rows] == ["second", "first"]
    assert rows[0][0].plain == "12:01  second"


def test_an_agents_info_line_names_its_snapshot():
    from harbor.agent_view import info
    box = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/snapshot": "base"})
    assert "from saved snapshot base" in info(Pick(box, agent(True))).plain


def test_a_snapshot_row_shows_status_name_size_source_and_age():
    from harbor.core import Snapshot
    from harbor.snapshots_view import snapshot_row
    names = {"b1": "agent-tools"}
    ready = Snapshot("base", "ready", "b1", 1_300_000_000, None, NOW - timedelta(hours=2))
    failed = Snapshot("old", "failed", "gone", None, "disk full", NOW - timedelta(days=3))
    assert snapshot_row(ready, names, NOW).plain == "● ready  base  1.3 GB  from agent-tools  2h ago"
    assert snapshot_row(failed, names, NOW).plain == "▲ failed: disk full  old  from gone  3d ago"


def test_an_event_row_shows_time_kind_sandbox_and_reason():
    from harbor.dashboard import event_row
    from harbor.live import LiveEvent
    event = LiveEvent("evt_1", "sandbox.degraded", "b1", "agent-fix", reason="disk 95% full")
    assert event_row(NOW, event).plain == "12:00  ▲ degraded  agent-fix  disk 95% full"
    assert event_row(NOW, LiveEvent("evt_2", "sandbox.ready", "b1")).plain == "12:00  ● ready  b1"


def test_load_is_cpu_and_memory_as_percentages():
    from harbor.dashboard import load_text
    assert load_text({"boat.sandbox.cpu.utilization": 0.25,
                      "boat.sandbox.memory.utilization": 0.4}) == "cpu 25%  mem 40%"
    assert load_text({}) == ""


def test_an_agent_row_ends_with_its_load_when_there_is_one():
    assert agent_row(Pick(UP, agent(True)), NOW, "cpu 25%").plain.endswith("tacoda/harbor  cpu 25%")


def test_a_row_fits_its_lines_to_the_panel():
    from harbor.dashboard import fit
    row = fit(agent_row(Pick(UP, agent(True)), NOW), width=14, lines=2)
    first, second = row.plain.split("\n")
    assert first == "● working  co…" and second == "Fix the test …"


def test_an_inbox_row_shows_age_kind_agent_and_what_it_said():
    from harbor.dashboard import inbox_row
    from harbor.inbox import Item
    item = Item("k", "asks", "Ship it?", "b1", NOW)
    assert inbox_row(item, {"b1": "agent-fix"}).plain == "12:00  ? asks  agent-fix\nShip it?"
    item = Item("k", "saved snapshot", "base is ready")
    assert inbox_row(item, {}).plain == "◆ saved snapshot\nbase is ready"
