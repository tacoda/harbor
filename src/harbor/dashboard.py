"""Home: every agent at a glance. Three numbers, then one line per agent.

Each agent has exactly one sandbox, so a line is both. Home only shows; Enter
opens an agent's view, where the work happens. The rules are plain functions,
so they are easy to test.
"""

from datetime import UTC, datetime, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import OptionList
from textual.widgets.option_list import Option

from harbor.core import Box, state_word
from harbor.inbox import Item
from harbor.live import LiveEvent
from harbor.view import Pick

STOP_WARNING = timedelta(minutes=15)
RESULT_LIMIT = 100
INBOX_LOOKS = {"asks": ("?", "yellow"), "waiting": ("○", "cyan"), "error": ("▲", "red"),
               "degraded": ("▲", "yellow"), "saved snapshot": ("◆", "green")}
SCROLLBAR = 2


def agents_title(fleet: list[Pick]) -> str:
    """`Agents · 2 working · $2.99 this month · n starts one`. No cost data, no cost."""
    costs = [p.box.cost for p in fleet if p.box.cost is not None]
    working = sum(1 for p in fleet if p.agent and p.agent.running)
    cost = f" · ${sum(costs):.2f} this month" if costs else ""
    return f"Agents · {working} working{cost} · n starts one"


def inbox_title(count: int) -> str:
    return f"Inbox · {count} · p prompt · x dismiss · Enter opens"


def stops_soon(box: Box, now: datetime) -> bool:
    return box.stops_at is not None and box.stops_at - now < STOP_WARNING


def status(pick: Pick, now: datetime) -> Text:
    """What one agent is doing, most urgent first."""
    box, agent = pick.box, pick.agent
    if box.issue:
        return Text(f"▲ {box.issue}", "red")
    if not agent:
        return Text(f"■ {state_word(box.state)}, no agent", "dim")
    if agent.running:
        return Text("● working", "cyan")
    when = "  ◷ auto-stop soon" if stops_soon(box, now) else ""
    if not box.live:
        when = ", stopped"
    if agent.asks:
        return Text(f"? asks{when}", "yellow")
    return Text(f"○ waiting{when}", "dim")


EVENT_LOOKS = {"ready": ("●", "green"), "hydrated": ("●", "green"), "recovered": ("●", "green"),
               "archived": ("■", "dim"), "degraded": ("▲", "yellow"), "error": ("▲", "red")}
EVENT_LIMIT = 200


def event_row(at: datetime, event: LiveEvent) -> Text:
    """`12:00  ▲ degraded  agent-fix  disk 95% full`"""
    kind = event.type.removeprefix("sandbox.")
    mark, color = EVENT_LOOKS.get(kind, ("?", "dim"))
    reason = f"  {event.reason}" if event.reason else ""
    return Text.assemble((f"{at:%H:%M}  ", "dim"), (f"{mark} {kind}", color),
                         f"  {event.sandbox_name or event.sandbox_id}", (reason, "dim"))


def inbox_row(item: Item, names: dict[str, str]) -> Text:
    """Two lines: `12:00  ? asks  agent-fix`, then what it said."""
    mark, color = INBOX_LOOKS.get(item.kind, ("·", "dim"))
    who = names.get(item.box_id, item.box_id) if item.box_id else ""
    return Text.assemble((f"{item.at:%H:%M}  " if item.at else "", "dim"),
                         (f"{mark} {item.kind}", color), (f"  {who}" if who else "", "bold"),
                         "\n", item.text.strip().split("\n")[0])


def load_text(values: dict[str, float]) -> str:
    """`cpu 25%  mem 40%`, from a sandbox's newest gauges."""
    parts = [(label, values.get(f"boat.sandbox.{name}.utilization"))
             for label, name in (("cpu", "cpu"), ("mem", "memory"))]
    return "  ".join(f"{label} {value:.0%}" for label, value in parts if value is not None)


def agent_row(pick: Pick, now: datetime, load: str = "") -> Text:
    """Two lines: `● working  codex`, then `Fix the flaky test  tacoda/harbor  cpu 25%`."""
    agent, labels = pick.agent, pick.box.labels
    harness = (agent.harness if agent else None) or "-"
    task = (agent.preview if agent else "") or labels.get("harbor/task") or pick.box.name
    repo = labels.get("harbor/repo", "")
    return Text.assemble(status(pick, now), "  ", (harness, "bold"), "\n", task,
                         (f"  {repo}" if repo else "", "dim"), (f"  {load}" if load else "", "cyan"))


def fit(text: Text, width: int, lines: int = 1) -> Text:
    """A row never wraps: it keeps its first lines, each ending in … at the panel's edge."""
    kept = text.split("\n")[:lines] or [Text("")]
    for line in kept:
        line.truncate(max(width, 10), overflow="ellipsis")
    return Text("\n").join(kept)


def result_rows(pick: Pick) -> list[tuple[Text, str]]:
    """Every reply the agent wrote, newest first: (row, the whole reply)."""
    results = sorted(pick.agent.results if pick.agent else (),
                     key=lambda r: r.at.timestamp() if r.at else 0, reverse=True)
    return [(Text.assemble((f"{r.at:%H:%M}  " if r.at else "", "dim"), r.text.strip()), r.text)
            for r in results[:RESULT_LIMIT]]


def fill(panel: OptionList, rows: list[Text], empty: str, keep: int | None = None) -> None:
    """Replace a list's rows, each as many lines as the list's `row_lines` (1 by default),
    and keep a highlighted row if it still exists."""
    width = (panel.content_region.width or 200) - SCROLLBAR  # leave room for a scrollbar
    lines = getattr(panel, "row_lines", 1)
    panel.clear_options()
    options = [Option(fit(text, width, lines)) for text in rows]
    panel.add_options(options or [Option(Text(empty, "dim"), disabled=True)])
    if keep is not None and keep < len(rows):
        panel.highlighted = keep


class InboxList(OptionList):
    """The inbox on Home. Its keys act on the highlighted item."""

    BINDINGS = [Binding("p", "act('prompt')", "Prompt"),
                Binding("x", "act('dismiss')", "Dismiss")]

    def action_act(self, action: str) -> None:
        self.post_message(Dashboard.Acted(action))


class Dashboard(Vertical):
    class Acted(Message):
        """A key on the inbox: prompt, dismiss, or open."""

        def __init__(self, action: str):
            super().__init__()
            self.action = action

    class Highlighted(Message):
        """The cursor is on an agent, in the agent list or the inbox."""

        def __init__(self, box_id: str | None):
            super().__init__()
            self.box_id = box_id

    class Opened(Message):
        """Enter on an agent: open its view."""

        def __init__(self, pick: Pick):
            super().__init__()
            self.pick = pick

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.fleet: list[Pick] = []
        self.items: list[Item] = []

    def compose(self) -> ComposeResult:
        yield InboxList(id="inbox")
        yield OptionList(id="agents")
        yield OptionList(id="events")

    def on_mount(self) -> None:
        self.query_one("#agents").border_title = agents_title([])
        events = self.query_one("#events")
        events.border_title = "Live events · newest first"
        events.display = False  # shows once the first event arrives
        for two_line in ("#agents", "#inbox"):
            self.query_one(two_line).row_lines = 2
        inbox = self.query_one("#inbox")
        inbox.border_title = inbox_title(0)

    def show_inbox(self, items: list[Item]) -> None:
        self.items = items
        panel = self.query_one("#inbox", InboxList)
        panel.border_title = inbox_title(len(items))
        names = {p.box.id: p.box.name for p in self.fleet}
        fill(panel, [inbox_row(item, names) for item in items], "Nothing needs you.",
             min(panel.highlighted or 0, max(len(items) - 1, 0)))

    def item(self) -> Item | None:
        index = self.query_one("#inbox", InboxList).highlighted
        return self.items[index] if index is not None and index < len(self.items) else None

    def show_events(self, events: list[tuple[datetime, LiveEvent]]) -> None:
        panel = self.query_one("#events", OptionList)
        panel.display = bool(events)
        fill(panel, [event_row(at, event) for at, event in events[:EVENT_LIMIT]], "")

    def show(self, fleet: list[Pick], now: datetime | None = None,
             gauges: dict[str, dict[str, float]] | None = None) -> None:
        now = now or datetime.now(UTC)
        panel = self.query_one("#agents", OptionList)
        keep = self.key_at(panel.highlighted)  # from the old fleet, so the cursor stays put
        self.fleet = fleet
        self.query_one("#agents", OptionList).border_title = agents_title(fleet)
        ids = [p.box.id for p in fleet]
        gauges = gauges or {}
        rows = [agent_row(p, now, load_text(gauges.get(p.box.id, {}))) for p in fleet]
        fill(panel, rows, "No agents. Press n to start one.",
             ids.index(keep) if keep in ids else 0)

    def key_at(self, index: int | None) -> str | None:
        return self.fleet[index].box.id if index is not None and index < len(self.fleet) else None

    def copy_text(self) -> str:
        return self.key_at(self.query_one("#agents", OptionList).highlighted) or ""

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        """Only your own cursor moves the details: a refresh refilling a list must not."""
        if event.option_list.has_focus:
            self.follow(event.option_list)

    def on_descendant_focus(self, event) -> None:
        """Moving into a list shows the agent under its cursor."""
        self.follow(event.widget)

    def follow(self, widget) -> None:
        """Tell the app which agent is under this list's cursor, if it is one of ours."""
        if box_id := self.box_under(widget.id):
            self.post_message(self.Highlighted(box_id))

    def box_under(self, list_id: str | None) -> str | None:
        if list_id == "agents":
            return self.highlighted_box()
        item = self.item() if list_id == "inbox" else None
        return item.box_id if item else None

    def highlighted_box(self) -> str | None:
        return self.key_at(self.query_one("#agents", OptionList).highlighted)

    def select(self, box_id: str) -> None:
        """Put the agent list's cursor on this agent."""
        ids = [p.box.id for p in self.fleet]
        if box_id in ids:
            self.query_one("#agents", OptionList).highlighted = ids.index(box_id)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_list.id == "inbox":
            self.post_message(self.Acted("open"))
        elif event.option_index < len(self.fleet):
            self.post_message(self.Opened(self.fleet[event.option_index]))
