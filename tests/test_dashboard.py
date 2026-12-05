from datetime import UTC, datetime, timedelta

from harbor.core import Agent, Box
from harbor.dashboard import attention_rows, metrics
from harbor.view import picks

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def fleet(*boxes):
    return list(boxes)


def agent(running, id_="a1"):
    return Agent(id_, "codex", None, running=running, preview="fix")


def texts(rows):
    return [text.plain for text, _ in rows]


def test_metrics_count_up_running_waiting_and_cost():
    items = picks(fleet(
        (Box("b1", "web", "running", live=True, cost=1.5), [agent(True), agent(False, "a2")]),
        (Box("b2", "old", "archived", live=False, cost=0.25), [])))
    assert metrics(items) == [("sandboxes up", "1 / 2"), ("agents running", "1"),
                              ("waiting on you", "1"), ("cost this month", "$1.75")]


def test_attention_orders_problems_then_stopping_then_finished_then_idle():
    soon = NOW + timedelta(minutes=5)
    items = picks(fleet(
        (Box("b1", "busy", "running", live=True, stops_at=soon), [agent(True)]),
        (Box("b2", "done", "idle", live=True), [agent(False, "a2")]),
        (Box("b3", "broke", "error", live=False, issue="error: boom"), [])))
    rows = texts(attention_rows(items, NOW))
    assert rows[0].startswith("■ broke  error: boom")
    assert "busy  stops by itself soon" in rows[1]
    assert rows[2].startswith("○ codex · done  finished:")
    assert "done  is up with nothing running" in rows[3]
    assert len(rows) == 4


def test_a_quiet_workspace_needs_nothing():
    items = picks(fleet((Box("b1", "old", "archived", live=False), [])))
    assert attention_rows(items, NOW) == []
