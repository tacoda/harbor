"""Home: every agent at a glance. Three numbers, then one line per agent.

Each agent has exactly one sandbox, so a line is both. Home only shows; Enter
opens an agent's view, where the work happens. The rules are plain functions,
so they are easy to test.
"""

from datetime import UTC, datetime, timedelta

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from harbor.core import Box, state_word
from harbor.inbox import Item
from harbor.live import LiveEvent
from harbor.view import Pick

STOP_WARNING = timedelta(minutes=15)
RESULT_LIMIT = 100
CARDS = 3  # agents working, in inbox, cost this month
INBOX_LOOKS = {"asks": ("?", "yellow"), "waiting": ("○", "cyan"), "error": ("▲", "red"),
               "degraded": ("▲", "yellow"), "saved snapshot": ("◆", "green")}
SCROLLBAR = 2


def metrics(fleet: list[Pick], inbox: int = 0) -> list[tuple[str, str]]:
    costs = [p.box.cost for p in fleet if p.box.cost is not None]
    working = sum(1 for p in fleet if p.agent and p.agent.running)
    return [
        ("agents working", str(working)),
        ("in inbox", str(inbox)),
        ("cost this month", f"${sum(costs):.2f}" if costs else "n/a"),
    ]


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
    """`12:00  ? asks  agent-fix  Ship it?`"""
    mark, color = INBOX_LOOKS.get(item.kind, ("·", "dim"))
    who = names.get(item.box_id, item.box_id) if item.box_id else ""
    return Text.assemble((f"{item.at:%H:%M}  " if item.at else "", "dim"),
                         (f"{mark} {item.kind}", color), (f"  {who}" if who else "", "bold"),
                         f"  {item.text}")


def load_text(values: dict[str, float]) -> str:
    """`cpu 25%  mem 40%`, from a sandbox's newest gauges."""
    parts = [(label, values.get(f"boat.sandbox.{name}.utilization"))
             for label, name in (("cpu", "cpu"), ("mem", "memory"))]
    return "  ".join(f"{label} {value:.0%}" for label, value in parts if value is not None)


def agent_row(pick: Pick, now: datetime, load: str = "") -> Text:
    """`● working  codex  Fix the flaky test  tacoda/harbor  cpu 25%`"""
    agent, labels = pick.agent, pick.box.labels
    harness = (agent.harness if agent else None) or "-"
    task = (agent.preview if agent else "") or labels.get("harbor/task") or pick.box.name
    repo = labels.get("harbor/repo", "")
    return Text.assemble(status(pick, now), "  ", (harness, "bold"), "  ", task,
                         (f"  {repo}" if repo else "", "dim"), (f"  {load}" if load else "", "cyan"))


def one_line(text: Text, width: int) -> Text:
    """A row never wraps: it ends in … where the panel ends (OptionList would wrap it)."""
    text = text.copy()
    text.plain = text.plain.splitlines()[0] if text.plain else ""
    text.truncate(max(width, 10), overflow="ellipsis")
    return text


def result_rows(pick: Pick) -> list[tuple[Text, str]]:
    """Every reply the agent wrote, newest first: (row, the whole reply)."""
    results = sorted(pick.agent.results if pick.agent else (),
                     key=lambda r: r.at.timestamp() if r.at else 0, reverse=True)
    return [(Text.assemble((f"{r.at:%H:%M}  " if r.at else "", "dim"), r.text.strip()), r.text)
            for r in results[:RESULT_LIMIT]]


def fill(panel: OptionList, rows: list[Text], empty: str, keep: int | None = None) -> None:
    """Replace a list's rows, one line each, and keep a highlighted row if it still exists."""
    width = (panel.content_region.width or 200) - SCROLLBAR  # leave room for a scrollbar
    panel.clear_options()
    options = [Option(one_line(text, width)) for text in rows]
    panel.add_options(options or [Option(Text(empty, "dim"), disabled=True)])
    if keep is not None and keep < len(rows):
        panel.highlighted = keep


class InboxList(OptionList):
    """The inbox on Home. Its keys act on the highlighted item."""

    BINDINGS = [Binding("y", "act('approve')", "Approve"), Binding("d", "act('deny')", "Deny"),
                Binding("p", "act('feedback')", "Prompt"),
                Binding("x", "act('dismiss')", "Dismiss")]

    def action_act(self, action: str) -> None:
        self.post_message(Dashboard.Acted(action))


class Dashboard(Vertical):
    class Acted(Message):
        """A key on the inbox: approve, deny, feedback, dismiss, or open."""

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
        self.inbox_count = 0

    def compose(self) -> ComposeResult:
        with Horizontal(id="metrics"):
            for index in range(CARDS):
                yield Static(classes="metric", id=f"metric-{index}")
        yield InboxList(id="inbox")
        yield OptionList(id="agents")
        yield OptionList(id="events")

    def on_mount(self) -> None:
        self.query_one("#agents").border_title = "Agents · Enter opens one · n starts one"
        events = self.query_one("#events")
        events.border_title = "Live events · newest first"
        events.display = False  # shows once the first event arrives
        inbox = self.query_one("#inbox")
        inbox.border_title = "Inbox · y approve · d deny · p prompt · x dismiss · Enter opens"
        inbox.display = False

    def show_inbox(self, items: list[Item]) -> None:
        self.items = items
        self.inbox_count = len(items)
        panel = self.query_one("#inbox", InboxList)
        panel.display = bool(items)
        names = {p.box.id: p.box.name for p in self.fleet}
        fill(panel, [inbox_row(item, names) for item in items], "",
             min(panel.highlighted or 0, max(len(items) - 1, 0)))
        self.show_cards()

    def item(self) -> Item | None:
        index = self.query_one("#inbox", InboxList).highlighted
        return self.items[index] if index is not None and index < len(self.items) else None

    def show_cards(self) -> None:
        for index, (label, value) in enumerate(metrics(self.fleet, self.inbox_count)):
            card = Text.assemble((value, "bold"), "\n", (label, "dim"))
            self.query_one(f"#metric-{index}", Static).update(card)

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
        self.show_cards()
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
