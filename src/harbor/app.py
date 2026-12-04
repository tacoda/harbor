"""Harbor: one screen for Boat sandboxes and the agents inside them."""

import webbrowser
from dataclasses import dataclass, replace

from boat_sdk.models.conversation import Conversation
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label, RichLog, Static, Tree

from harbor.boat import Boat, Order
from harbor.dispatch import Dispatch

# Boat answers conversation calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
STATE_STYLE = {"ready": "green", "idle": "green", "running": "cyan", "error": "red"}


@dataclass(frozen=True)
class Pick:
    """What a tree row points at: a sandbox, or one agent inside it."""

    sandbox: Sandbox
    agent: Conversation | None = None

    @property
    def key(self) -> tuple[str, str | None]:
        return (self.sandbox.id, self.agent.id if self.agent else None)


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


def sandbox_label(sandbox: Sandbox) -> Text:
    style = STATE_STYLE.get(sandbox.state, "dim")
    return Text.assemble(("■ ", style), sandbox.name, (f"  {sandbox.state}", style))


def agent_label(agent: Conversation) -> Text:
    dot = ("● ", "cyan") if agent.running else ("○ ", "dim")
    preview = agent.last_prompt_preview or "(no prompt yet)"
    return Text.assemble(dot, (agent.last_harness or "agent", "bold"), "  ", (preview, "dim"))


def describe(pick: Pick) -> Text:
    if pick.agent:
        a = pick.agent
        rows = [("agent", a.id), ("harness", a.last_harness), ("model", a.last_model),
                ("prompts", a.prompts), ("running", a.running)]
    else:
        s = pick.sandbox
        rows = [("sandbox", s.name), ("id", s.id), ("state", s.state), ("type", s.type),
                ("environment", s.environment), ("auto-stop", s.archive_after),
                ("desktop", s.desktop_available), ("error", s.error)]
    return Text("\n").join(
        Text.assemble((f"{name:>12}  ", "dim"), str(value)) for name, value in rows if value is not None
    )


def render_event(event: SandboxEvent) -> Text:
    data = event.data or {}
    if event.type == "prompt":
        return Text.assemble(("› ", "bold cyan"), data.get("prompt", ""))
    if event.type == "steer":
        return Text.assemble(("» ", "bold yellow"), data.get("message", ""))
    if event.type == "response" and data.get("content"):
        return Text(data["content"])
    return Text(event.type, style="dim")


class Harbor(App):
    TITLE = "Harbor"
    CSS = """
    #fleet { width: 45%; border-right: solid $panel-lighten-2; }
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
        Binding("n", "new_sandbox", "New"),
        Binding("s", "stop", "Stop"),
        Binding("r", "resume", "Resume"),
        Binding("f", "fork", "Fork"),
        Binding("e", "rename", "Rename"),
        Binding("x", "delete", "Delete"),
        Binding("a", "new_agent", "Agent"),
        Binding("p", "prompt", "Prompt"),
        Binding("t", "steer", "Steer"),
        Binding("i", "interrupt", "Interrupt"),
        Binding("o", "desktop", "Desktop"),
        Binding("g", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, boat: Boat, provider: str = "claude", poll_seconds: float = 5.0):
        super().__init__()
        self.boat = boat
        self.last = Order(prompt="", provider=provider)  # the form remembers provider and model
        self.poll_seconds = poll_seconds

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal():
            yield Tree("fleet", id="fleet")
            with Vertical():
                yield Static("Loading sandboxes…", id="detail")
                yield RichLog(id="log", wrap=True)
        yield Footer()

    def on_mount(self) -> None:
        tree = self.query_one(Tree)
        tree.show_root = False
        tree.focus()
        self.reload()
        self.set_interval(self.poll_seconds, self.reload)

    # Loading

    def _call(self, fn, *args):
        """Run a Boat call in a worker thread. Show failures instead of crashing."""
        try:
            return True, fn(*args)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.call_from_thread(self.notify, str(error)[:300], title="Boat error", severity="error")
            return False, None

    def _agents_of(self, sandbox: Sandbox) -> list[Conversation]:
        if sandbox.state not in LIVE:
            return []
        ok, agents = self._call(self.boat.agents, sandbox.id)
        return agents if ok else []

    @work(thread=True, exclusive=True, group="load")
    def reload(self) -> None:
        ok, sandboxes = self._call(self.boat.sandboxes)
        if ok:
            fleet = [(s, self._agents_of(s)) for s in sandboxes]
            self.call_from_thread(self._show_fleet, fleet)

    def _show_fleet(self, fleet: list[tuple[Sandbox, list[Conversation]]]) -> None:
        tree = self.query_one(Tree)
        keep = self._pick().key if self._pick() else None
        tree.clear()
        target = None
        for sandbox, agents in fleet:
            node = tree.root.add(sandbox_label(sandbox), data=Pick(sandbox), expand=True)
            for agent in agents:
                node.add_leaf(agent_label(agent), data=Pick(sandbox, agent))
            target = target or self._find(node, keep)
        target = target or (tree.root.children[0] if fleet else None)
        if target:
            # Node line numbers exist only after the tree renders.
            self.call_after_refresh(tree.move_cursor, target)
        if not fleet:
            self.query_one("#detail", Static).update("No sandboxes. Press n to create one.")

    @staticmethod
    def _find(node, key):
        for candidate in [node, *node.children]:
            if candidate.data.key == key:
                return candidate
        return None

    @work(thread=True, exclusive=True, group="events")
    def load_events(self, pick: Pick) -> None:
        ok, events = self._call(self.boat.events, pick.sandbox.id, pick.agent.id)
        if ok:
            self.call_from_thread(self._show_events, events)

    def _show_events(self, events: list[SandboxEvent]) -> None:
        log = self.query_one(RichLog)
        log.clear()
        for event in events:
            log.write(render_event(event))

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted) -> None:
        pick = event.node.data
        if pick is None:  # the hidden root
            return
        self.query_one("#detail", Static).update(describe(pick))
        self.query_one(RichLog).clear()
        if pick.agent:
            self.load_events(pick)

    # Selection

    def _pick(self) -> Pick | None:
        node = self.query_one(Tree).cursor_node
        return node.data if node else None

    def _sandbox(self) -> Sandbox | None:
        pick = self._pick()
        if not pick:
            self.notify("Select a sandbox first.", severity="warning")
        return pick.sandbox if pick else None

    def _agent(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.agent):
            self.notify("Select an agent first.", severity="warning")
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
        self._ask("Name for the new sandbox", lambda name: self._act(
            f"Creating {name}", self.boat.create, name))

    def action_stop(self) -> None:
        if s := self._sandbox():
            self._act(f"Stopping {s.name}", self.boat.stop, s.id)

    def action_resume(self) -> None:
        if s := self._sandbox():
            self._act(f"Resuming {s.name}", self.boat.resume, s.id)

    def action_fork(self) -> None:
        if s := self._sandbox():
            self._act(f"Forking {s.name}", self.boat.fork, s.id)

    def action_rename(self) -> None:
        if s := self._sandbox():
            self._ask("New name", lambda name: self._act(
                f"Renamed to {name}", self.boat.rename, s.id, name), s.name)

    def action_delete(self) -> None:
        if s := self._sandbox():
            self._ask(f"Delete {s.name} for good? Type {s.id} to confirm",
                      lambda typed: self._delete(s, typed))

    def _delete(self, sandbox: Sandbox, typed: str) -> None:
        if typed != sandbox.id:
            self.notify("Delete canceled: the id did not match.", severity="warning")
            return
        self._act(f"Deleting {sandbox.name}", self.boat.delete, sandbox.id)

    def _order(self, title: str, new_sandbox: bool, then) -> None:
        def remember(order: Order | None) -> None:
            if order:
                self.last = replace(self.last, provider=order.provider, model=order.model)
                then(order)
        self.push_screen(Dispatch(title, self.last, new_sandbox), remember)

    def action_dispatch(self) -> None:
        def go(order: Order) -> None:
            self.notify(f"Dispatching {order.provider} agent. Waiting for the sandbox…")
            self._act("Dispatched: agent started", self.boat.dispatch, order)
        self._order("Dispatch: new sandbox + agent", True, go)

    def action_new_agent(self) -> None:
        if s := self._sandbox():
            self._order(f"New agent on {s.name}", False, lambda order: self._act(
                "Agent started", self.boat.new_agent, s.id, order))

    def action_prompt(self) -> None:
        if p := self._agent():
            self._ask("Prompt", lambda text: self._act(
                "Prompt sent", self.boat.prompt, p.sandbox.id, p.agent.id, text,
                p.agent.last_harness))

    def action_steer(self) -> None:
        if p := self._agent():
            self._ask("Steer the running turn", lambda text: self._act(
                "Steer sent", self.boat.steer, p.sandbox.id, p.agent.id, text))

    def action_interrupt(self) -> None:
        if p := self._agent():
            self._act("Interrupted", self.boat.interrupt, p.sandbox.id, p.agent.id)

    @work(thread=True)
    def action_desktop(self) -> None:
        sandbox = self.call_from_thread(self._sandbox)
        if not sandbox:
            return
        ok, url = self._call(self.boat.desktop_url, sandbox.id)
        if ok and url:
            webbrowser.open(url)
        elif ok:
            self.call_from_thread(self.notify, "Desktop is not ready yet. Try again.")
