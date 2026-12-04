"""The workspace dashboard: metrics, what is running, and what needs you.

The rules are plain functions over picks, so they are easy to test. The widget
only lays them out. Enter on any row makes that row the current pick.
"""

from datetime import UTC, datetime, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from harbor.view import Pick, agent_label, box_label, picks

STOP_WARNING = timedelta(minutes=15)


def in_scope(fleet, pick: Pick | None) -> list[Pick]:
    """Everything in the current workspace, or in every workspace with no pick."""
    return [p for p in picks(fleet) if pick is None or p.space.name == pick.space.name]


def busy_boxes(items: list[Pick]) -> set[str]:
    """Ids of the boxes with at least one running agent."""
    return {p.box.id for p in items if p.agent and p.agent.running}


def waiting(items: list[Pick]) -> list[Pick]:
    """Agents that finished on a box that is still up: they wait for a person."""
    return [p for p in items if p.agent and not p.agent.running and p.box.live]


def box_rows(items: list[Pick]) -> list[Pick]:
    return [p for p in items if p.box and not p.agent]


def metrics(items: list[Pick]) -> list[tuple[str, str]]:
    boxes = [p.box for p in box_rows(items)]
    costs = [b.cost for b in boxes if b.cost is not None]
    running = sum(1 for p in items if p.agent and p.agent.running)
    return [
        ("sandboxes up", f"{sum(b.live for b in boxes)} / {len(boxes)}"),
        ("agents running", str(running)),
        ("waiting on you", str(len(waiting(items)))),
        ("cost this month", f"${sum(costs):.2f}" if costs else "n/a"),
    ]


def running_rows(items: list[Pick]) -> list[tuple[Text, Pick]]:
    """Working agents first, then every sandbox that is up."""
    agents = [(agent_label(p.agent) + Text(f"  · {p.box.name}", "dim"), p)
              for p in items if p.agent and p.agent.running]
    boxes = [(box_label(p.box), p) for p in box_rows(items) if p.box.live]
    return agents + boxes


def stops_soon(pick: Pick, now: datetime) -> bool:
    stops_at = pick.box.stops_at
    return stops_at is not None and stops_at - now < STOP_WARNING


def attention_rows(items: list[Pick], now: datetime) -> list[tuple[Text, Pick]]:
    """What needs a person, most urgent first."""
    busy, boxes = busy_boxes(items), box_rows(items)
    problems = [(Text.assemble(("■ ", "red"), (p.box.name, "bold"), f"  {p.box.issue}"), p)
                for p in boxes if p.box.issue]
    stopping = [(Text.assemble(("◷ ", "yellow"), (p.box.name, "bold"),
                               "  stops by itself soon while an agent works"), p)
                for p in boxes if p.box.id in busy and stops_soon(p, now)]
    finished = [(agent_label(p.agent) + Text(f"  · {p.box.name} · finished", "dim"), p)
                for p in waiting(items)]
    idle = [(Text.assemble(("■ ", "yellow"), (p.box.name, "bold"),
                           "  is up with nothing running. Stop it (s) to save cost."), p)
            for p in boxes if p.box.live and p.box.id not in busy]
    return problems + stopping + finished + idle


class Dashboard(Vertical):
    class Picked(Message):
        def __init__(self, pick: Pick):
            super().__init__()
            self.pick = pick

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.rows: dict[str, list[Pick]] = {"running": [], "attention": []}

    def compose(self) -> ComposeResult:
        with Horizontal(id="metrics"):
            for index in range(4):
                yield Static(classes="metric", id=f"metric-{index}")
        with Horizontal(id="panels"):
            yield OptionList(id="running")
            yield OptionList(id="attention")

    def on_mount(self) -> None:
        self.query_one("#running").border_title = "Running"
        self.query_one("#attention").border_title = "Needs attention"

    def show(self, fleet, pick: Pick | None, now: datetime | None = None) -> None:
        items = in_scope(fleet, pick)
        for index, (label, value) in enumerate(metrics(items)):
            card = Text.assemble((value, "bold"), "\n", (label, "dim"))
            self.query_one(f"#metric-{index}", Static).update(card)
        now = now or datetime.now(UTC)
        self._fill("running", running_rows(items), "Nothing is running.")
        self._fill("attention", attention_rows(items, now), "Nothing needs you.")

    def _fill(self, name: str, rows: list[tuple[Text, Pick]], empty: str) -> None:
        """Replace a panel's rows and keep the highlighted line across refreshes."""
        panel = self.query_one(f"#{name}", OptionList)
        keep = panel.highlighted
        panel.clear_options()
        self.rows[name] = [pick for _, pick in rows]
        options = [Option(text) for text, _ in rows] or [Option(Text(empty, "dim"), disabled=True)]
        panel.add_options(options)
        if keep is not None and keep < len(rows):
            panel.highlighted = keep

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        rows = self.rows[event.option_list.id]
        if event.option_index < len(rows):
            self.post_message(self.Picked(rows[event.option_index]))
