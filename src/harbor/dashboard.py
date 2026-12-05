"""Home: a global view of what is going on. Four numbers, then one line per sandbox.

Home only shows. Every operation happens in a sandbox's view (Enter opens it).
The rules are plain functions, so they are easy to test.
"""

from datetime import UTC, datetime, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from harbor.core import Box
from harbor.view import Pick, agent_label, box_label, picks

STOP_WARNING = timedelta(minutes=15)
RESULT_LIMIT = 100
SCROLLBAR = 2


def waiting(items: list[Pick]) -> list[Pick]:
    """Agents that finished on a box that is still up: they wait for a person."""
    return [p for p in items if p.agent and not p.agent.running and p.box.live]


def metrics(items: list[Pick]) -> list[tuple[str, str]]:
    boxes = [p.box for p in items if not p.agent]
    costs = [b.cost for b in boxes if b.cost is not None]
    running = sum(1 for p in items if p.agent and p.agent.running)
    return [
        ("sandboxes up", f"{sum(b.live for b in boxes)} / {len(boxes)}"),
        ("agents running", str(running)),
        ("waiting on you", str(len(waiting(items)))),
        ("cost this month", f"${sum(costs):.2f}" if costs else "n/a"),
    ]


def stops_soon(box: Box, now: datetime) -> bool:
    return box.stops_at is not None and box.stops_at - now < STOP_WARNING


def count(mark: str, number: int, word: str, style: str) -> Text | None:
    return Text(f"{mark} {number} {word}", style) if number else None


def problem(box: Box) -> Text | None:
    return Text(f"▲ {box.issue}", "red") if box.issue else None


def stopping(box: Box, running: int, now: datetime) -> Text | None:
    """Only worth saying while an agent works: the stop would cut it off."""
    return Text("◷ stops soon", "yellow") if running and stops_soon(box, now) else None


def idle(box: Box, running: int) -> Text | None:
    return Text("$ idle, still billing", "yellow") if box.live and not running else None


def badges(box: Box, agents: list, now: datetime) -> Text:
    """What needs a look on one sandbox, most urgent first."""
    running = sum(a.running for a in agents)
    done = [a for a in agents if not a.running] if box.live else []
    asks = sum(a.asks for a in done)
    found = [problem(box), stopping(box, running, now), count("●", running, "running", "cyan"),
             count("?", asks, "asks", "yellow"), count("○", len(done) - asks, "waiting", "dim"),
             idle(box, running)]
    return Text("  ").join(text for text in found if text)


def one_line(text: Text, width: int) -> Text:
    """A row never wraps: it ends in … where the panel ends (OptionList would wrap it)."""
    text = text.copy()
    text.plain = text.plain.splitlines()[0] if text.plain else ""
    text.truncate(max(width, 10), overflow="ellipsis")
    return text


def agent_rows(box: Box, agents: list, marks: dict) -> list[tuple[Text, Pick]]:
    """The sandbox's own row, then one row per agent."""
    rows = [(box_label(box), Pick(box))]
    for agent in agents:
        pick = Pick(box, agent)
        mark = Text(f"  {marks[pick.key]}", "cyan") if pick.key in marks else Text()
        rows.append((Text("    ") + agent_label(agent) + mark, pick))
    return rows


def result_rows(box: Box, agents: list) -> list[tuple[Text, Pick, str]]:
    """Every reply the sandbox's agents wrote, newest first: (row, its agent, the reply)."""
    found = [(result, Pick(box, agent)) for agent in agents for result in agent.results]
    found.sort(key=lambda pair: pair[0].at.timestamp() if pair[0].at else 0, reverse=True)
    rows = []
    for result, pick in found[:RESULT_LIMIT]:
        when = f"{result.at:%H:%M}  " if result.at else ""
        head = Text.assemble((when, "dim"), (pick.agent.harness or "agent", "bold"), "  ",
                             result.text.strip())
        rows.append((head, pick, result.text))
    return rows


def fill(panel: OptionList, rows: list[Text], empty: str, keep: int | None = None) -> None:
    """Replace a list's rows, one line each, and keep a highlighted row if it still exists."""
    width = (panel.content_region.width or 200) - SCROLLBAR  # leave room for a scrollbar
    panel.clear_options()
    options = [Option(one_line(text, width)) for text in rows]
    panel.add_options(options or [Option(Text(empty, "dim"), disabled=True)])
    if keep is not None and keep < len(rows):
        panel.highlighted = keep


class Dashboard(Vertical):
    class Opened(Message):
        """Enter on a sandbox: open its view."""

        def __init__(self, box: Box):
            super().__init__()
            self.box = box

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.boxes: list[Box] = []

    def compose(self) -> ComposeResult:
        with Horizontal(id="metrics"):
            for index in range(4):
                yield Static(classes="metric", id=f"metric-{index}")
        yield OptionList(id="sandboxes")

    def on_mount(self) -> None:
        self.query_one("#sandboxes").border_title = "Sandboxes · Enter opens one"

    def show(self, fleet, now: datetime | None = None) -> None:
        for index, (label, value) in enumerate(metrics(picks(fleet))):
            card = Text.assemble((value, "bold"), "\n", (label, "dim"))
            self.query_one(f"#metric-{index}", Static).update(card)
        now = now or datetime.now(UTC)
        panel = self.query_one("#sandboxes", OptionList)
        keep = self.key_at(panel.highlighted)
        self.boxes = [box for box, _ in fleet]
        rows = [box_label(box) + Text("   ") + badges(box, agents, now) for box, agents in fleet]
        ids = [box.id for box in self.boxes]
        fill(panel, rows, "No sandboxes. Press n to create one.",
             ids.index(keep) if keep in ids else 0)

    def key_at(self, index: int | None) -> str | None:
        return self.boxes[index].id if index is not None and index < len(self.boxes) else None

    def copy_text(self) -> str:
        return self.key_at(self.query_one("#sandboxes", OptionList).highlighted) or ""

    def highlight(self, box_id: str) -> None:
        panel = self.query_one("#sandboxes", OptionList)
        ids = [box.id for box in self.boxes]
        if box_id in ids:
            panel.highlighted = ids.index(box_id)
        panel.focus()

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_index < len(self.boxes):
            self.post_message(self.Opened(self.boxes[event.option_index]))
