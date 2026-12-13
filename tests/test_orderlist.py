from datetime import datetime, timedelta

import pytest

from harbor import orderlist
from harbor.config import Settings
from harbor.core import Agent, Order


def managed(**changes):
    values = {"name": "a", "prompt": "do a", "provider": "prime-agent"}
    values.update(changes)
    return orderlist.ManagedOrder(**values)


class FakeBoat:
    def __init__(self, fail=()):
        self.started = []
        self.fail = set(fail)

    def start_agent(self, order: Order, auto_stop_seconds=None, env=None):
        if order.prompt in self.fail:
            raise RuntimeError(f"{order.prompt} failed")
        self.started.append(order)
        number = len(self.started)
        return f"box{number}", f"agent{number}"


def write(path, *orders, **list_fields):
    orderlist.save(orderlist.OrderList(orders=tuple(orders), **list_fields), path)


def test_the_list_round_trips_with_schedules_and_dependencies(tmp_path):
    path = tmp_path / "orders.toml"
    when = datetime(2026, 12, 13, 9, 30).astimezone()
    write(path, managed(name="docs", every="1h", last_status="ok", last_run=when),
          managed(name="review", depends_on=("docs",), at="18:00", days=("mon", "wed")),
          every="24h", last_status="failed", last_message="one failed")
    loaded = orderlist.load(path)
    assert [order.name for order in loaded.orders] == ["docs", "review"]
    assert loaded.orders[0].every == "1h"
    assert loaded.orders[0].last_status == "ok"
    assert loaded.orders[1].depends_on == ("docs",)
    assert loaded.orders[1].days == ("mon", "wed")
    assert loaded.every == "24h"
    assert loaded.last_status == "failed"


def test_a_cycle_or_missing_dependency_is_refused(tmp_path):
    path = tmp_path / "orders.toml"
    with pytest.raises(ValueError):
        write(path, managed(name="a", depends_on=("b",)),
              managed(name="b", depends_on=("a",)))
    with pytest.raises(ValueError):
        write(path, managed(name="a", depends_on=("missing",)))
    with pytest.raises(ValueError):
        write(path, managed(name="a"), managed(name="a"))


def test_a_run_starts_dependencies_first_and_gives_each_order_its_own_sandbox(tmp_path):
    path = tmp_path / "orders.toml"
    write(path, managed(name="a", prompt="a"),
          managed(name="b", prompt="b", depends_on=("a",)),
          managed(name="c", prompt="c", depends_on=("b",)))
    boat = FakeBoat()
    results = orderlist.run(boat, Settings(), ["c"], path=path, wait=False)
    assert [order.prompt for order in boat.started] == ["a", "b", "c"]
    assert [status for _, status in results] == ["ok", "ok", "ok"]
    loaded = orderlist.load(path)
    assert [order.last_status for order in loaded.orders] == ["ok", "ok", "ok"]


def test_a_failed_dependency_skips_its_dependents(tmp_path):
    path = tmp_path / "orders.toml"
    write(path, managed(name="a", prompt="a"), managed(name="b", prompt="b", depends_on=("a",)))
    boat = FakeBoat(fail={"a"})
    results = orderlist.run(boat, Settings(), ["b"], path=path, wait=False)
    assert results == [("a", "failed"), ("b", "skipped")]
    loaded = orderlist.load(path)
    assert loaded.orders[0].last_status == "failed"
    assert loaded.orders[1].last_status == "skipped"


def test_run_all_uses_dependency_order(tmp_path, monkeypatch):
    path = tmp_path / "orders.toml"
    write(path, managed(name="later", prompt="later", depends_on=("first",)),
          managed(name="first", prompt="first"))
    boat = FakeBoat()
    monkeypatch.setattr(orderlist, "wait_for_agent", lambda *args, **kwargs: None)
    results = orderlist.run_all(boat, Settings(), path=path, log=lambda text: None)
    assert [order.prompt for order in boat.started] == ["first", "later"]
    assert all(status == "ok" for _, status in results)


def test_due_orders_and_a_due_list_are_collected(tmp_path, monkeypatch):
    path = tmp_path / "orders.toml"
    now = datetime(2026, 12, 13, 12, 0).astimezone()
    write(path, managed(name="old", prompt="old", every="1h",
                        last_run=now - timedelta(hours=2)),
          managed(name="future", prompt="future", every="1h",
                  last_run=now - timedelta(minutes=5)),
          every="24h", last_run=now - timedelta(days=2))
    monkeypatch.setattr(orderlist, "wait_for_agent", lambda *args, **kwargs: None)
    boat = FakeBoat()
    orderlist.run_due(boat, Settings(), path=path, now=now, log=lambda text: None)
    assert {order.prompt for order in boat.started} == {"old", "future"}
    loaded = orderlist.load(path)
    assert loaded.last_status == "ok"
    assert all(order.last_status == "ok" for order in loaded.orders)


def test_an_order_schedule_only_runs_that_order(tmp_path, monkeypatch):
    path = tmp_path / "orders.toml"
    now = datetime(2026, 12, 13, 12, 0).astimezone()
    write(path, managed(name="due", prompt="due", every="1h",
                        last_run=now - timedelta(hours=2)),
          managed(name="not-due", prompt="not-due", every="1h", last_run=now))
    monkeypatch.setattr(orderlist, "wait_for_agent", lambda *args, **kwargs: None)
    boat = FakeBoat()
    orderlist.run_due(boat, Settings(), path=path, now=now, log=lambda text: None)
    assert [order.prompt for order in boat.started] == ["due"]


def test_wait_for_agent_waits_until_the_turn_ends():
    class Turning:
        def __init__(self):
            self.calls = 0

        def agents(self, box_id):
            self.calls += 1
            return [Agent("a", "codex", None, running=self.calls < 2, prompts=1)]

    boat = Turning()
    orderlist.wait_for_agent(boat, "box", "a", poll=0.001)
    assert boat.calls == 2


def test_only_one_scheduler_holds_the_lock(tmp_path):
    path = tmp_path / "scheduler.lock"
    first = orderlist.SchedulerLock(path)
    second = orderlist.SchedulerLock(path)
    assert first.active and not second.active
    first.release()
    third = orderlist.SchedulerLock(path)
    assert third.active
    third.release()
