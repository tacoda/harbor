"""Harbor: every workspace, its boxes, and the agents inside them, found by search."""

import webbrowser
from dataclasses import replace
from functools import partial

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label, RichLog, Static

from harbor.console import Console
from harbor.core import Agent, Box, Line, Order
from harbor.dashboard import Dashboard
from harbor.dispatch import Choices, Dispatch
from harbor.find import Navigate
from harbor.local import pin, public_key, ssh_command
from harbor.view import Pick, Space, agent_label, box_label, picks, space_label

LINE_STYLE = {"prompt": ("› ", "bold cyan"), "steer": ("» ", "bold yellow")}


class Ask(ModalScreen[str | None]):
    """One-line question. Enter answers, Escape cancels."""

    BINDINGS = [Binding("escape", "dismiss", "Cancel")]

    def __init__(self, question: str, value: str = ""):
        super().__init__()
        self.question = question
        self.value = value

    def compose(self) -> ComposeResult:
        with Vertical(id="ask"):
            yield Label(self.question)
            yield Input(value=self.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip() or None)


def describe(pick: Pick) -> Text:
    if pick.agent:
        a = pick.agent
        rows = (("agent", a.id), ("harness", a.harness), ("model", a.model),
                ("prompts", a.prompts), ("running", a.running))
    elif pick.box:
        rows = pick.box.details
    else:
        rows = (("workspace", pick.space.title), ("error", pick.space.error or None))
    return Text("\n").join(
        Text.assemble((f"{name:>12}  ", "dim"), str(value)) for name, value in rows if value is not None
    )


def search_text(pick: Pick) -> str:
    if pick.agent:
        harness = pick.agent.harness or "agent"
        return f"agent {harness}: {pick.agent.preview} · {pick.box.name}"
    if pick.box:
        return f"sandbox {pick.box.name} · {pick.space.name} · {pick.box.state}"
    return f"workspace {pick.space.name}"


def render_line(line: Line) -> Text:
    if line.kind in LINE_STYLE:
        return Text.assemble(LINE_STYLE[line.kind], line.text)
    return Text(line.text, style="dim" if line.kind == "info" else "")


def related(item: Pick, pick: Pick | None) -> bool:
    """True when `item` contains `pick` or sits inside it. Everything is, with no pick."""
    if pick is None:
        return True
    a, b = item.path, pick.path
    n = min(len(a), len(b))
    return a[:n] == b[:n]


def row(item: Pick) -> Text:
    if item.agent:
        return Text("      ") + agent_label(item.agent)
    if item.box:
        return Text("  ") + box_label(item.box)
    return space_label(item.space)


def overview(fleet, pick: Pick | None) -> list[Text]:
    """The workspace or sandbox in view, with what is inside it."""
    return [row(item) for item in picks(fleet) if related(item, pick)]


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = App.COMMANDS | {Navigate}
    CSS = """
    #detail { height: auto; padding: 0 1; border-bottom: solid $panel-lighten-2; }
    #log { padding: 0 1; }
    #dashboard { height: 1fr; }
    #metrics { height: 5; }
    .metric { width: 1fr; height: 5; border: round $panel-lighten-2; text-align: center;
              content-align: center middle; }
    #panels { height: 1fr; }
    #sandboxes, #attention { width: 1fr; border: round $panel-lighten-2; }
    #target { height: 1; padding: 0 1; }
    #consoles { height: 1fr; }
    Ask { align: center middle; }
    #ask { width: 70; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    Dispatch { align: center middle; }
    #dispatch { width: 80; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    #dispatch #title { text-style: bold; margin-bottom: 1; }
    #dispatch .hint { color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("d", "dispatch", "Dispatch"),
        Binding("a", "new_agent", "Agent"),
        Binding("n", "new_sandbox", "New"),
        Binding("s", "stop", "Stop"),
        Binding("r", "resume", "Resume"),
        Binding("f", "fork", "Fork"),
        Binding("e", "rename", "Rename"),
        Binding("x", "delete", "Delete"),
        Binding("p", "prompt", "Prompt"),
        Binding("t", "steer", "Steer"),
        Binding("i", "interrupt", "Interrupt"),
        Binding("c", "ssh", "SSH"),
        Binding("o", "desktop", "Open"),
        Binding("slash", "command_palette", "Find"),
        Binding("escape", "back", "Back"),
        Binding("g", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, spaces: list[Space], poll_seconds: float = 5.0):
        super().__init__()
        self.spaces = spaces
        self.last = Order(prompt="", provider="")  # the form remembers your provider and model
        self.poll_seconds = poll_seconds
        self.repos: dict[str, list[str]] = {}  # workspace name -> owner/name, from gh
        self.fleet: list = []  # [(space, [(box, [agent])])] from the last refresh
        self.current: Pick | None = None  # what the screen shows
        self.target: Pick | None = None  # the dashboard row keys act on, when there is one
        self.view = "board"  # board, detail, or console
        self.consoles: dict[str, Console] = {}  # box id -> open shell

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Loading workspaces…", id="detail")
        yield Dashboard(id="dashboard")
        yield RichLog(id="log", wrap=True)
        yield Vertical(id="consoles")
        yield Footer()

    def on_mount(self) -> None:
        self.reload()
        self.load_repos()
        self.set_interval(self.poll_seconds, self.reload)

    @work(thread=True, group="repos")
    def load_repos(self) -> None:
        for space in self.spaces:
            ok, repos = self._call(space.repos)
            self.repos[space.name] = repos if ok else []

    # Loading

    def _call(self, fn, *args):
        """Run a backend call in a worker thread. Show failures instead of crashing."""
        try:
            return True, fn(*args)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.call_from_thread(self.notify, str(error)[:300], title="Harbor", severity="error")
            return False, None

    def _load_space(self, space: Space):
        if not space.backend:
            return []
        ok, boxes = self._call(space.backend.boxes)
        return [(box, self._agents_of(space, box)) for box in boxes] if ok else []

    def _agents_of(self, space: Space, box: Box) -> list[Agent]:
        if not box.live:
            return []
        ok, agents = self._call(space.backend.agents, box.id)
        return agents if ok else []

    @work(thread=True, exclusive=True, group="load")
    def reload(self) -> None:
        fleet = [(space, self._load_space(space)) for space in self.spaces]
        self.call_from_thread(self._show_fleet, fleet)

    def _show_fleet(self, fleet) -> None:
        """Keep the current pick (with fresh data) if it still exists, else the first workspace."""
        self.fleet = fleet
        everything = picks(fleet)
        keep = self.current.key if self.current else None
        fresh = next((p for p in everything if p.key == keep), None)
        pick = fresh or (everything[0] if everything else None)
        if self.view == "console":
            self.current = pick  # a refresh never pulls you out of a shell
            return
        self.select(pick)

    def select(self, pick: Pick | None) -> None:
        """Make `pick` current. A workspace (or nothing) shows the dashboard."""
        self.current = pick
        self.sub_title = pick.space.title if pick else ""
        if pick is None or pick.box is None:
            self._show_board(pick)
            return
        self._show_view("detail")
        self.query_one("#detail", Static).update(describe(pick))
        log = self.query_one(RichLog)
        log.clear()
        if pick.agent:
            self.load_events(pick)
            return
        for line in overview(self.fleet, pick):
            log.write(line)

    def _show_board(self, pick: Pick | None) -> None:
        """The dashboard. The target survives only while it is in the same workspace."""
        self._show_view("board")
        same_space = self.target and pick and self.target.space.name == pick.space.name
        self.target = self.target if same_space else None
        self.query_one(Dashboard).show(self.fleet, pick, set(self.consoles))

    def _show_view(self, view: str) -> None:
        self.view = view
        self.query_one("#dashboard").display = view == "board"
        self.query_one("#detail").display = self.query_one("#log").display = view == "detail"
        self.query_one("#consoles").display = view == "console"

    def on_dashboard_picked(self, message: Dashboard.Picked) -> None:
        self.select(message.pick)

    def on_dashboard_targeted(self, message: Dashboard.Targeted) -> None:
        self.target = message.pick
        self.query_one(Dashboard).show_target(Text(search_text(message.pick)))

    def action_back(self) -> None:
        """Step out: from an agent to its sandbox, from a sandbox to its workspace."""
        pick = self.current
        if pick and pick.box:
            self.select(Pick(pick.space, pick.box) if pick.agent else Pick(pick.space))

    def entries(self) -> list[tuple[str, str, object]]:
        """What search offers: (text, help, action) for every pick and every live shell."""
        found = []
        for pick in picks(self.fleet):
            found.append((search_text(pick), pick.space.title, partial(self.select, pick)))
            if pick.shell:
                text = f"shell {pick.box.name} · {pick.space.name}"
                found.append((text, "SSH into this sandbox", partial(self.open_shell, pick)))
        return found

    def open_shell(self, pick: Pick) -> None:
        self.target = pick
        self.action_ssh()

    @work(thread=True, exclusive=True, group="events")
    def load_events(self, pick: Pick) -> None:
        ok, lines = self._call(pick.space.backend.events, pick.box.id, pick.agent.id)
        if ok:
            self.call_from_thread(self._show_lines, lines)

    def _show_lines(self, lines: list[Line]) -> None:
        log = self.query_one(RichLog)
        log.clear()
        for line in lines:
            log.write(render_line(line))

    # Selection

    def _pick(self) -> Pick | None:
        """On the dashboard, the highlighted row. Elsewhere, what the screen shows."""
        if self.view == "board" and self.target:
            return self.target
        return self.current

    def _space(self) -> Space | None:
        pick = self._pick()
        if not (pick and pick.space.backend):
            self.notify(pick.space.error if pick else "No workspace selected.", severity="warning")
            return None
        return pick.space

    def _box(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.box):
            self.notify("Find a sandbox first (ctrl+p).", severity="warning")
            return None
        return pick

    def _agent(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.agent):
            self.notify("Find an agent first (ctrl+p).", severity="warning")
            return None
        return pick

    # Doing things

    def _ask(self, question: str, then, value: str = "") -> None:
        self.push_screen(Ask(question, value), lambda answer: answer and then(answer))

    @work(thread=True)
    def _act(self, done: str, fn, *args) -> None:
        ok, _ = self._call(fn, *args)
        if ok:
            self.call_from_thread(self.notify, done)
            self.call_from_thread(self.reload)

    def action_refresh(self) -> None:
        self.reload()

    def action_new_sandbox(self) -> None:
        if space := self._space():
            self._ask(f"Name for the new sandbox in {space.name}", lambda name: self._act(
                f"Creating {name}", space.backend.create, name))

    def action_stop(self) -> None:
        if p := self._box():
            self._act(f"Stopping {p.box.name}", p.space.backend.stop, p.box.id)

    def action_resume(self) -> None:
        if p := self._box():
            self._act(f"Resuming {p.box.name}", p.space.backend.resume, p.box.id)

    def action_fork(self) -> None:
        if p := self._box():
            self._act(f"Forking {p.box.name}", p.space.backend.fork, p.box.id)

    def action_rename(self) -> None:
        if p := self._box():
            self._ask("New name", lambda name: self._act(
                f"Renamed to {name}", p.space.backend.rename, p.box.id, name), p.box.name)

    def action_delete(self) -> None:
        if p := self._box():
            self._ask(f"Delete {p.box.name} for good? Type {p.box.id} to confirm",
                      lambda typed: self._delete(p, typed))

    def _delete(self, pick: Pick, typed: str) -> None:
        if typed != pick.box.id:
            self.notify("Delete canceled: the id did not match.", severity="warning")
            return
        self._act(f"Deleting {pick.box.name}", pick.space.backend.delete, pick.box.id)

    def _order(self, title: str, space: Space, new_sandbox: bool, then) -> None:
        def remember(order: Order | None) -> None:
            if order:
                self.last = replace(self.last, provider=order.provider, model=order.model)
                then(order)
        running = self._live_boxes(space) if new_sandbox else []
        choices = Choices(space.backend.providers, self.repos.get(space.name, []), new_sandbox,
                          running)
        form = Dispatch(title, self.last, choices)
        self.push_screen(form, remember)

    def _live_boxes(self, space: Space) -> list[tuple[str, str]]:
        """(label, id) of the workspace's sandboxes that are up, from the last refresh."""
        boxes = next((boxes for s, boxes in self.fleet if s.name == space.name), [])
        return [(f"{box.name} · {box.state}", box.id) for box, _ in boxes if box.live]

    def action_dispatch(self) -> None:
        if not (space := self._space()):
            return

        def go(order: Order) -> None:
            self.notify(f"Dispatching {order.provider} agent in {space.name}…")
            self._act("Dispatched: agent started", space.backend.dispatch, order)
        self._order(f"Dispatch in {space.name}", space, True, go)

    def action_new_agent(self) -> None:
        if p := self._box():
            self._order(f"New agent on {p.box.name}", p.space, False, lambda order: self._act(
                "Agent started", p.space.backend.dispatch, replace(order, sandbox=p.box.id)))

    def action_prompt(self) -> None:
        if p := self._agent():
            self._ask("Prompt", lambda text: self._act(
                "Prompt sent", p.space.backend.prompt, p.box.id, p.agent, text))

    def action_steer(self) -> None:
        if p := self._agent():
            self._ask("Steer the running turn", lambda text: self._act(
                "Steer sent", p.space.backend.steer, p.box.id, p.agent.id, text))

    def action_interrupt(self) -> None:
        if p := self._agent():
            self._act("Interrupted", p.space.backend.interrupt, p.box.id, p.agent.id)

    @work(thread=True)
    def action_ssh(self) -> None:
        pick = self.call_from_thread(self._box)
        if not pick:
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Resume it first (r).", severity="warning")
            return
        if pick.box.id in self.consoles:
            self.call_from_thread(self._show_console, pick.box.id)
            return
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(self._attach, pick, argv)

    @staticmethod
    def _ssh_argv(pick: Pick) -> list[str]:
        target = pick.space.backend.ssh(pick.box.id, public_key(pick.space.key))
        return ssh_command(target, pick.space.key, pinned=pin(target))

    def _attach(self, pick: Pick, argv: list[str]) -> None:
        console = Console(argv, f"shell {pick.box.name} · {pick.space.name}")
        self.consoles[pick.box.id] = console
        self.query_one("#consoles").mount(console)
        self._show_console(pick.box.id)

    def _show_console(self, box_id: str) -> None:
        for shown, console in self.consoles.items():
            console.display = shown == box_id
        self._show_view("console")
        self.consoles[box_id].focus()

    def on_console_left(self) -> None:
        """ctrl+]: back to the dashboard or detail. The shell keeps running."""
        self.select(self.current)
        if self.view == "board":
            self.query_one("#sandboxes").focus()

    def on_console_closed(self, message: Console.Closed) -> None:
        box_id = next((k for k, c in self.consoles.items() if c is message.console), None)
        self.consoles.pop(box_id, None)
        message.console.remove()
        self.notify("Shell closed.")
        if self.view == "console":
            self.on_console_left()

    def on_unmount(self) -> None:
        for console in self.consoles.values():
            console.close()

    @work(thread=True)
    def action_desktop(self) -> None:
        pick = self.call_from_thread(self._box)
        if not pick:
            return
        ok, url = self._call(pick.space.backend.desktop_url, pick.box.id)
        if ok and url:
            webbrowser.open(url)
        elif ok:
            self.call_from_thread(self.notify, "Nothing to open yet. Try again.")
