from io import StringIO
from types import SimpleNamespace

from harbor import orderlist
from harbor.cli import Streams, parser
from harbor.config import Settings
from harbor.order_cli import list_orders, orders_command, run_orders


def managed(name, **changes):
    values = {"name": name, "prompt": f"do {name}", "provider": "prime-agent"}
    values.update(changes)
    return orderlist.ManagedOrder(**values)


class FakeBoat:
    def __init__(self):
        self.started = []

    def start_agent(self, order, auto_stop_seconds=None, env=None):
        self.started.append(order.prompt)
        return "box", "agent"


def test_orders_list_prints_schedule_status_and_dependencies(tmp_path, monkeypatch):
    path = tmp_path / "orders.toml"
    monkeypatch.setattr(orderlist, "ORDER_LIST_PATH", path)
    orderlist.save(orderlist.OrderList(orders=(
        managed("docs", every="24h", last_status="ok"),
        managed("review", depends_on=("docs",), at="09:00", days=("mon",)),
    ), every="12h"), path)
    out, err = StringIO(), StringIO()
    assert list_orders(Settings(), Streams(out=out, err=err)) == 0
    text = out.getvalue()
    assert "docs" in text and "review" in text
    assert "every 24h" in text and "after docs" in text and "list schedule" in text


def test_run_orders_runs_a_named_order(tmp_path, monkeypatch):
    path = tmp_path / "orders.toml"
    monkeypatch.setattr(orderlist, "ORDER_LIST_PATH", path)
    monkeypatch.setattr(orderlist, "wait_for_agent", lambda *args, **kwargs: None)
    orderlist.save(orderlist.OrderList(orders=(managed("docs"),)), path)
    boat = FakeBoat()

    class Connected(Settings):
        def connect(self):
            return boat

    out, err = StringIO(), StringIO()
    code = run_orders(SimpleNamespace(name="docs", all=False), Connected(),
                      Streams(out=out, err=err))
    assert code == 0
    assert boat.started == ["do docs"]
    assert "ok" in out.getvalue()


def test_the_parser_has_orders_list_run_and_daemon():
    args = parser().parse_args(["orders", "run", "docs"])
    assert args.command == "orders" and args.orders_command == "run" and args.name == "docs"
    args = parser().parse_args(["orders", "run", "--all"])
    assert args.all is True
    args = parser().parse_args(["orders", "daemon"])
    assert args.orders_command == "daemon"
    args = parser().parse_args(["orders"])
    assert args.orders_command is None
    assert orders_command(args, Settings(), Streams(out=StringIO(), err=StringIO())) == 0
