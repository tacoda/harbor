"""The dashboard, Harbor's home: metrics, every sandbox, and what needs you.

The rules are plain functions over picks, so they are easy to test. The widget
only lays them out. The highlighted row is the target of every key, so you act
on a sandbox without leaving the dashboard. Enter opens the row.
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


def busy_boxes(items: list[Pick]) -> set[str]:
    """Ids of the boxes with at least one running agent."""
    return {p.box.id for p in items if p.agent and p.agent.running}


def waiting(items: list[Pick]) -> list[Pick]:
    """Agents that finished on a box that is still up: they wait for a person."""
    return [p for p in items if p.agent and not p.agent.running and p.box.live]


def box_rows(items: list[Pick]) -> list[Pick]:
    return [p for p in items if not p.agent]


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


def sandbox_row(p: Pick, marks: dict) -> Text:
    """A row, with its mark (pane open, hidden) when it has one."""
    mark = Text(f"  {marks[p.key]}", "cyan") if p.key in marks else Text()
    if p.agent:
        return Text("    ") + agent_label(p.agent) + mark
    return box_label(p.box) + mark


def sandbox_rows(items: list[Pick], marks: dict) -> list[tuple[Text, Pick]]:
    """Every sandbox, each followed by its agents."""
    return [(sandbox_row(p, marks), p) for p in items]


def waiting_row(p: Pick) -> Text:
    """`? codex · web  asks: …` or `○ codex · web  finished: …`, from its last reply."""
    mark, verb = ("? ", "asks") if p.agent.asks else ("○ ", "finished")
    said = p.agent.reply.strip().splitlines()[-1] if p.agent.reply.strip() else "(no reply text)"
    return Text.assemble((mark, "yellow" if p.agent.asks else "dim"),
                         (p.agent.harness or "agent", "bold"), (f" · {p.box.name}  ", "dim"),
                         (f"{verb}: ", "dim"), said)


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
    finished = [(waiting_row(p), p) for p in waiting(items)]
    idle = [(Text.assemble(("■ ", "yellow"), (p.box.name, "bold"),
                           "  is up with nothing running. Stop it (s) to save cost."), p)
            for p in boxes if p.box.live and p.box.id not in busy]
    return problems + stopping + finished + idle


def one_line(text: Text, width: int) -> Text:
    """A row never wraps: it ends in … where the panel ends (OptionList would wrap it)."""
    text = text.copy()
    text.plain = text.plain.splitlines()[0] if text.plain else ""
    text.truncate(max(width, 10), overflow="ellipsis")
    return text


RESULT_LIMIT = 100
SCROLLBAR = 2


def result_rows(items: list[Pick]) -> list[tuple[Text, Pick, str]]:
    """Every reply every agent wrote, newest first: (row, its agent, the full reply)."""
    found = [(result, p) for p in items if p.agent for result in p.agent.results]
    found.sort(key=lambda pair: pair[0].at.timestamp() if pair[0].at else 0, reverse=True)
    rows = []
    for result, p in found[:RESULT_LIMIT]:
        when = f"{result.at:%H:%M}  " if result.at else ""
        head = Text.assemble((when, "dim"), (p.agent.harness or "agent", "bold"),
                             (f" · {p.box.name}  ", "dim"), result.text.strip())
        rows.append((head, p, result.text))
    return rows


class Dashboard(Vertical):
    class Picked(Message):
        """Enter on a row: open it. A result row carries the reply's full text."""

        def __init__(self, pick: Pick, text: str = ""):
            super().__init__()
            self.pick, self.text = pick, text

    class Targeted(Picked):
        """A row was highlighted: keys now act on it."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.rows: dict[str, list[Pick]] = {"sandboxes": [], "attention": [], "results": []}
        self.replies: list[str] = []  # the full text of each Results row

    def compose(self) -> ComposeResult:
        with Horizontal(id="metrics"):
            for index in range(4):
                yield Static(classes="metric", id=f"metric-{index}")
        yield Static(id="target")
        with Vertical(id="panels"):
            yield OptionList(id="sandboxes")
            yield OptionList(id="attention")
            yield OptionList(id="results")

    def on_mount(self) -> None:
        self.query_one("#sandboxes").border_title = "Sandboxes"
        self.query_one("#attention").border_title = "Needs attention"
        self.query_one("#results").border_title = "Results"

    def show_target(self, label: Text) -> None:
        self.query_one("#target", Static).update(Text.assemble(("keys act on  ", "dim"), label))

    def show(self, fleet, marks: dict | None = None, now: datetime | None = None) -> None:
        items = picks(fleet)
        for index, (label, value) in enumerate(metrics(items)):
            card = Text.assemble((value, "bold"), "\n", (label, "dim"))
            self.query_one(f"#metric-{index}", Static).update(card)
        now = now or datetime.now(UTC)
        rows = sandbox_rows(items, marks or {})
        self._fill("sandboxes", rows, "No sandboxes. Press n to create one.")
        self._fill("attention", attention_rows(items, now), "Nothing needs you.")
        results = result_rows(items)
        self.replies = [text for _, _, text in results]
        self._fill("results", [(row, pick) for row, pick, _ in results], "No results yet.")

    def _fill(self, name: str, rows: list[tuple[Text, Pick]], empty: str) -> None:
        """Replace a panel's rows and keep the same row highlighted across refreshes."""
        panel = self.query_one(f"#{name}", OptionList)
        old = self.rows[name]
        keep = old[panel.highlighted].key if panel.highlighted is not None and old else None
        panel.clear_options()
        self.rows[name] = [pick for _, pick in rows]
        width = (panel.content_region.width or 200) - SCROLLBAR  # leave room for one
        options = [Option(one_line(text, width)) for text, _ in rows]
        options = options or [Option(Text(empty, "dim"), disabled=True)]
        panel.add_options(options)
        keys = [pick.key for pick in self.rows[name]]
        if keep in keys:
            panel.highlighted = keys.index(keep)

    def highlight(self, key: tuple) -> None:
        """Highlight and focus the sandbox list row with this key (from search)."""
        panel = self.query_one("#sandboxes", OptionList)
        keys = [pick.key for pick in self.rows["sandboxes"]]
        if key in keys:
            panel.highlighted = keys.index(key)
        panel.focus()

    def _row(self, event) -> Pick | None:
        rows = self.rows[event.option_list.id]
        return rows[event.option_index] if event.option_index < len(rows) else None

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if pick := self._row(event):
            results = event.option_list.id == "results"
            self.post_message(self.Picked(pick, self.replies[event.option_index] if results else ""))

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        event.stop()
        if pick := self._row(event):
            self.post_message(self.Targeted(pick))
