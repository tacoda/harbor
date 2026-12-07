from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Box, Result
from harbor.dashboard import agent_row, agents_title, result_rows, status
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


def test_status_makes_done_and_needs_you_obvious():
    broken = Box("b1", "x", "error", live=False, issue="error: boom")
    soon = Box("b1", "x", "idle", live=True, stops_at=NOW + timedelta(minutes=5))
    assert status(Pick(broken, agent(True)), NOW).plain == "✗ error: boom"
    assert status(Pick(UP, agent(True)), NOW).plain == "● working"
    assert status(Pick(UP, agent(False, "Ship it?")), NOW).plain == "? needs you"
    assert status(Pick(soon, agent(False, "Done.")), NOW).plain == "✓ done  ◷ auto-stop soon"
    assert status(Pick(ASLEEP, agent(False)), NOW).plain == "✓ done, stopped"
    assert status(Pick(ASLEEP, agent(False, "Ship it?")), NOW).plain == "? needs you, stopped"
    assert status(Pick(ASLEEP), NOW).plain == "■ no agent"


def test_a_live_sandbox_building_the_base_image_shows_it():
    building = Box("b1", "base-build", "ready", live=True, labels={"harbor/base": "building"})
    assert status(Pick(building), NOW).plain == "◌ building base"
    assert status(Pick(UP), NOW).plain == "■ no agent"
    starting = Box("b1", "agent-fix", "ready", live=True, labels={"harbor/task": "Fix it"})
    assert status(Pick(starting), NOW).plain == "■ no agent"  # an agent lands within seconds


def test_an_agent_row_shows_status_harness_task_and_repo():
    assert agent_row(Pick(UP, agent(True)), NOW).plain == (
        "● working  codex\nFix the test  tacoda/harbor")


def test_result_rows_are_newest_first():
    many = Agent("a1", "codex", None, False, results=(
        Result("first", NOW), Result("second", NOW + timedelta(minutes=1))))
    rows = result_rows(Pick(UP, many))
    assert [text for _, text in rows] == ["second", "first"]
    assert rows[0][0].plain == "12:01  second"


def test_a_row_fits_its_lines_to_the_panel():
    from harbor.dashboard import fit
    row = fit(agent_row(Pick(UP, agent(True)), NOW), width=14, lines=2)
    first, second = row.plain.split("\n")
    assert first == "● working  co…" and second == "Fix the test …"
