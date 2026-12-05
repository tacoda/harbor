from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Box, Result
from harbor.dashboard import badges, metrics, result_rows
from harbor.view import picks

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def agent(running, id_="a1", reply=""):
    results = (Result(reply, NOW),) if reply else ()
    return Agent(id_, "codex", None, running=running, preview="fix", results=results)


def test_metrics_count_up_running_waiting_and_cost():
    items = picks([(Box("b1", "web", "running", live=True, cost=1.5),
                    [agent(True), agent(False, "a2")]),
                   (Box("b2", "old", "archived", live=False, cost=0.25), [])])
    assert metrics(items) == [("sandboxes up", "1 / 2"), ("agents running", "1"),
                              ("waiting on you", "1"), ("cost this month", "$1.75")]


def test_badges_put_problems_first_and_say_what_waits():
    box = Box("b1", "web", "running", live=True, issue="degraded: firewall",
              stops_at=NOW + timedelta(minutes=5))
    text = badges(box, [agent(True), agent(False, "a2", "Ship it?"), agent(False, "a3", "Done.")],
                  NOW).plain
    assert text == "▲ degraded: firewall  ◷ stops soon  ● 1 running  ? 1 asks  ○ 1 waiting"


def test_an_idle_sandbox_says_it_still_bills_and_a_stopped_one_says_nothing():
    assert badges(Box("b1", "web", "idle", live=True), [], NOW).plain == "$ idle, still billing"
    assert badges(Box("b2", "old", "archived", live=False), [], NOW).plain == ""


def test_result_rows_are_newest_first_across_agents():
    box = Box("b1", "web", "idle", live=True)
    old = Agent("a1", "codex", None, False, results=(Result("first", NOW),))
    new = Agent("a2", "claude", None, False,
                results=(Result("second", NOW + timedelta(minutes=1)),))
    rows = result_rows(box, [old, new])
    assert [text for _, _, text in rows] == ["second", "first"]
    assert rows[0][0].plain == "12:01  claude  second"
