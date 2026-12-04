"""Harbor: every workspace, its boxes, and the agents inside them, found by search."""

import subprocess
import webbrowser
from dataclasses import dataclass, replace
from functools import partial

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label, RichLog, Static

from harbor.config import Workspace
from harbor.core import Agent, Backend, Box, Line, Order
from harbor.dispatch import Choices, Dispatch
from harbor.find import Navigate
from harbor.local import DEFAULT_KEY, list_repos, pin, public_key, ssh_command

STATE_STYLE = {"ready": "green", "idle": "green", "running": "cyan", "warm": "green",
               "error": "red"}
LINE_STYLE = {"prompt": ("› ", "bold cyan"), "steer": ("» ", "bold yellow")}


@dataclass(frozen=True)
class Space:
    """A workspace as the app sees it: connected, or the reason it is not."""

    name: str
    title: str
    backend: Backend | None
    error: str = ""
    workspace: Workspace | None = None

    @classmethod
    def of(cls, workspace: Workspace) -> "Space":
        try:
            return cls(workspace.name, workspace.title, workspace.connect(), workspace=workspace)
        except ValueError as error:
            return cls(workspace.name, workspace.title, None, str(error), workspace)

    @property
    def key(self) -> str:
        return self.workspace.key if self.workspace else DEFAULT_KEY

    def repos(self) -> list[str]:
        if not self.workspace:
            return []
        return list_repos(self.workspace.repo_owners, self.workspace.gh_user)


@dataclass(frozen=True)
class Pick:
    """What a tree row points at: a workspace, a box in it, or an agent in that box."""

    space: Space
    box: Box | None = None
    agent: Agent | None = None

    @property
    def key(self) -> tuple[str, str | None, str | None]:
        return (self.space.name, self.box and self.box.id, self.agent and self.agent.id)

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(part for part in self.key if part)

    @property
    def shell(self) -> bool:
        """A sandbox row (not an agent) that is up, so `ssh` can reach it."""
        return self.agent is None and bool(self.box and self.box.live)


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


def space_label(space: Space) -> Text:
    if space.error:
        return Text.assemble(("▲ ", "red"), (space.title, "bold"), (f"  {space.error}", "red"))
    return Text.assemble(("◆ ", "magenta"), (space.title, "bold"))


def box_label(box: Box) -> Text:
    style = STATE_STYLE.get(box.state, "dim")
    return Text.assemble(("■ ", style), box.name, (f"  {box.state}", style))


def agent_label(agent: Agent) -> Text:
    dot = ("● ", "cyan") if agent.running else ("○ ", "dim")
    preview = agent.preview or "(no prompt yet)"
    return Text.assemble(dot, (agent.harness or "agent", "bold"), "  ", (preview, "dim"))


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


HINT = "Press ctrl+p or / to find a workspace, sandbox, agent, or shell."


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


def picks(fleet) -> list[Pick]:
    """Every workspace, sandbox, and agent in the fleet, in display order."""
    found = []
    for space, boxes in fleet:
        found.append(Pick(space))
        for box, agents in boxes:
            found.append(Pick(space, box))
            found += [Pick(space, box, agent) for agent in agents]
    return found


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = App.COMMANDS | {Navigate}
    CSS = """
    #detail { height: auto; padding: 0 1; border-bottom: solid $panel-lighten-2; }
    #log { padding: 0 1; }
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
        self.current: Pick | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("Loading workspaces…", id="detail")
        yield RichLog(id="log", wrap=True)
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
        self.select(fresh or (everything[0] if everything else None))

    def select(self, pick: Pick | None) -> None:
        self.current = pick
        self.query_one("#detail", Static).update(describe(pick) if pick else HINT)
        log = self.query_one(RichLog)
        log.clear()
        if pick and pick.agent:
            self.load_events(pick)
            return
        for line in overview(self.fleet, pick):
            log.write(line)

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
        self.select(pick)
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
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(self._run_ssh, argv)

    @staticmethod
    def _ssh_argv(pick: Pick) -> list[str]:
        target = pick.space.backend.ssh(pick.box.id, public_key(pick.space.key))
        return ssh_command(target, pick.space.key, pinned=pin(target))

    def _run_ssh(self, argv: list[str]) -> None:
        with self.suspend():
            subprocess.run(argv, check=False)  # ssh exit codes are the session's, not errors
        self.reload()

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
