"""Harbor: a dashboard of Boat sandboxes and agents, with panes for shells and diffs.

The dashboard is home. Its highlighted row is what every key acts on. An agent
row shows its conversation under the lists, with a message box; Enter on a
sandbox row opens a shell pane.
"""

import time
import webbrowser
from dataclasses import replace
from functools import partial

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label

from harbor.agent_form import AgentForm
from harbor.artifacts_pane import ArtifactsPane
from harbor.boat import Boat
from harbor.config import Settings
from harbor.console import Console
from harbor.conversation import Conversation
from harbor.core import Agent, Box, Order, error_text
from harbor.dashboard import Dashboard
from harbor.find import Navigate
from harbor.local import Hidden, pin, public_key, ssh_command
from harbor.panes import Panes
from harbor.snapshots import NewSandbox, SnapshotsScreen
from harbor.view import Pick, picks, search_text

NO_TARGET = "Pick a sandbox first: highlight a row, or press / to search."
SNAPSHOT_CHECKS = 120  # 20 minutes at one check every 10 s
SNAPSHOT_EVERY = 10.0
APPROVE = "Approved. Go ahead."
DENY = "Denied. Don't do that."
RESUME_PROMPT = "Continue where you left off."
HIDDEN_NOTE = "Removed from Harbor; it still exists on Boat. h shows hidden agents."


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
        event.stop()
        self.dismiss(event.value.strip() or None)


def target_line(pick: Pick) -> Text:
    """The dashboard's line about the highlighted row."""
    if pick.agent:
        return Text(search_text(pick))
    values = [str(value) for name, value in pick.box.details if value is not None and name != "id"]
    return Text(" · ".join(values))


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = App.COMMANDS | {Navigate}
    CSS = """
    #dashboard { height: 1fr; }
    #conversation { height: 1fr; }
    #metrics { height: 5; }
    .metric { width: 1fr; height: 5; border: round $panel-lighten-2; text-align: center;
              content-align: center middle; }
    #panels { height: 1fr; }
    #sandboxes { height: 2fr; border: round $panel-lighten-2; }
    #attention { height: 1fr; border: round $panel-lighten-2; }
    #target { height: 1; padding: 0 1; }
    Ask { align: center middle; }
    #ask { width: 70; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    AgentForm { align: center middle; }
    #agent-form { width: 80; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    #agent-form #title { text-style: bold; margin-bottom: 1; }
    #agent-form .hint { color: $text-muted; margin-top: 1; }
    SnapshotsScreen, NewSandbox { align: center middle; }
    #snapshots, #new-sandbox { width: 70; height: auto; max-height: 80%; padding: 1 2;
                               background: $panel; border: tall $accent; }
    #snapshots OptionList { height: auto; max-height: 15; }
    #snapshots #title, #new-sandbox #title { text-style: bold; margin-bottom: 1; }
    #snapshots .hint, #new-sandbox .hint { color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("a", "new_agent", "Agent"),
        Binding("n", "new_sandbox", "New"),
        Binding("s", "stop", "Stop"),
        Binding("r", "resume", "Start"),
        Binding("f", "fork", "Fork"),
        Binding("e", "rename", "Rename"),
        Binding("x", "delete", "Delete"),
        Binding("y", "approve", "Approve"),
        Binding("d", "deny", "Deny"),
        Binding("p", "prompt", "Feedback"),
        Binding("t", "steer", "Steer"),
        Binding("i", "interrupt", "Interrupt"),
        Binding("c", "shell", "Shell"),
        Binding("v", "artifacts", "Artifacts"),
        Binding("o", "desktop", "Open"),
        Binding("w", "panes", "Panes"),
        Binding("S", "snapshots", "Snapshots"),
        Binding("f2", "next_pane", "Next pane"),
        Binding("slash", "command_palette", "Find"),
        Binding("escape", "home", "Home"),
        Binding("ctrl+right_square_bracket", "home", "Home", show=False),
        Binding("h", "toggle_hidden", "Hidden"),
        Binding("g", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def __init__(self, boat: Boat, settings: Settings, poll_seconds: float = 5.0,
                 hidden: Hidden | None = None):
        super().__init__()
        self.hidden = hidden or Hidden()  # agents removed from the screens, not from Boat
        self.show_hidden = False
        self.raw_fleet: list = []  # what Boat reported, hidden agents included
        self.boat = boat
        self.settings = settings
        self.poll_seconds = poll_seconds
        self.last = Order(prompt="", provider="")  # the form remembers your provider and model
        self.repos: list[str] = []  # owner/name, from gh
        self.snapshots: list = []  # saved snapshots, newest first
        self.snapshot_every = SNAPSHOT_EVERY  # seconds between checks on a saving snapshot
        self.fleet: list = []  # [(box, [agent])] from the last refresh
        self.target: Pick | None = None  # the highlighted dashboard row
        self.replies: dict[tuple, str] = {}  # (agent id, prompts) -> its last reply

    def compose(self) -> ComposeResult:
        yield Header()
        yield Dashboard(id="dashboard")
        yield Conversation(self.boat, id="conversation")
        yield Panes(id="panes")
        yield Footer()

    def on_mount(self) -> None:
        self._show_panes(False)
        self.reload()
        self.load_repos()
        self.set_interval(self.poll_seconds, self.reload)

    def on_unmount(self) -> None:
        for panes in self.query(Panes):  # gone already when the screen tore down first
            panes.close_all()

    # Loading

    def _call(self, fn, *args):
        """Run a Boat call in a worker thread. Show failures instead of crashing."""
        try:
            return True, fn(*args)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.call_from_thread(self.notify, error_text(error), title="Harbor", severity="error")
            return False, None

    @work(thread=True, group="repos")
    def load_repos(self) -> None:
        ok, repos = self._call(self.settings.repos)
        self.repos = repos if ok else []
        self.load_snapshots()

    def load_snapshots(self) -> None:
        """Runs in a worker thread."""
        ok, snapshots = self._call(self.boat.snapshots)
        self.snapshots = snapshots if ok else self.snapshots

    def _agents_of(self, box: Box) -> list[Agent]:
        if not box.live:
            return []
        ok, agents = self._call(self.boat.agents, box.id)
        return [self._with_reply(box, agent) for agent in agents] if ok else []

    def _with_reply(self, box: Box, agent: Agent) -> Agent:
        """A waiting agent, with what it said last. Fetched once per finished turn."""
        if agent.running:
            return agent
        turn = (agent.id, agent.prompts)
        if turn not in self.replies:
            ok, reply = self._call(self.boat.last_reply, box.id, agent.id)
            if not ok:
                return agent
            self.replies[turn] = reply
        return replace(agent, reply=self.replies[turn])

    @work(thread=True, exclusive=True, group="load")
    def reload(self) -> None:
        ok, boxes = self._call(self.boat.boxes)
        if ok:
            self.call_from_thread(self._show_fleet, [(box, self._agents_of(box)) for box in boxes])

    def _show_fleet(self, fleet) -> None:
        """New data everywhere: the dashboard, the target, and open agent panes."""
        self.raw_fleet = fleet
        fleet = [(box, [a for a in agents if self.show_hidden or a.id not in self.hidden])
                 for box, agents in fleet]
        self.fleet = fleet
        fresh = {pick.key: pick for pick in picks(fleet)}
        self.target = fresh.get(self.target.key) if self.target else None
        conversation = self.query_one(Conversation)
        if conversation.pick and conversation.pick.key in fresh:
            conversation.pick = fresh[conversation.pick.key]
        self.query_one(Dashboard).show(fleet, self._marks())

    def _marks(self) -> dict:
        """Row marks: an open pane, or an agent that is hidden but shown with h."""
        marks = {key: "▣ pane open" for key in self.query_one(Panes).open}
        marks |= {pick.key: "⊘ hidden" for pick in picks(self.fleet)
                  if pick.agent and pick.agent.id in self.hidden}
        return marks

    def action_toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self.notify("Showing hidden agents." if self.show_hidden else "Hiding hidden agents.")
        self._show_fleet(self.raw_fleet)

    # Views

    def _show_panes(self, shown: bool) -> None:
        self.query_one(Dashboard).display = not shown
        self.query_one(Panes).display = shown
        self._show_conversation()

    def _show_conversation(self) -> None:
        """Under the lists: the highlighted agent's conversation, or nothing."""
        conversation = self.query_one(Conversation)
        agent = self.target if self.target and self.target.agent else None
        conversation.display = bool(agent) and not self.query_one(Panes).display
        if agent:
            conversation.show_agent(agent)
        else:
            conversation.stop()

    def action_home(self) -> None:
        """Back to the dashboard. Open panes keep running."""
        self._show_panes(False)
        self.query_one("#sandboxes").focus()

    def action_panes(self) -> None:
        panes = self.query_one(Panes)
        key = panes.focused_key() or next(iter(panes.open), None)
        if key is None:
            self.notify("No panes open. Enter on a row opens one.", severity="warning")
            return
        self._show_pane(key)

    def action_next_pane(self) -> None:
        if key := self.query_one(Panes).next_key():
            self._show_pane(key)

    def _show_pane(self, key: tuple) -> None:
        self._show_panes(True)
        self.query_one(Panes).show(key)

    def on_dashboard_targeted(self, message: Dashboard.Targeted) -> None:
        self.target = message.pick
        self.query_one(Dashboard).show_target(target_line(message.pick))
        self._show_conversation()

    def on_dashboard_picked(self, message: Dashboard.Picked) -> None:
        self.open_pick(message.pick)

    def open_pick(self, pick: Pick) -> None:
        """An agent: its message box. A sandbox: a shell pane."""
        self.target = pick
        if pick.agent:
            self.talk_to(pick)
        else:
            self.action_shell()

    def talk_to(self, pick: Pick) -> None:
        """Highlight the agent and put the cursor in its message box."""
        self.focus_row(pick)
        self.target = pick
        self._show_conversation()
        self.call_after_refresh(self.query_one(Conversation).focus_input)

    def on_artifacts_pane_closed(self, message: ArtifactsPane.Closed) -> None:
        self._close(message.pane)

    def action_artifacts(self) -> None:
        """The artifacts pane for the highlighted sandbox (or the agent's sandbox)."""
        if not (p := self._box()):
            return
        if not p.box.live:
            self.notify("Start it first (r).", severity="warning")
            return
        key, panes = (p.box.id, "artifacts"), self.query_one(Panes)
        if key not in panes.open:
            agents = next((agents for box, agents in self.fleet if box.id == p.box.id), [])
            panes.add(key, ArtifactsPane(p.box, self.boat, agents))
        self._show_pane(key)

    def on_console_closed(self, message: Console.Closed) -> None:
        self.notify("Shell closed.")
        self._close(message.console)

    def on_console_left(self) -> None:
        self.action_home()

    def _close(self, pane) -> None:
        panes = self.query_one(Panes)
        panes.drop(pane)
        if not panes.open:
            self.action_home()

    def entries(self) -> list[tuple[str, str, object]]:
        """What search offers: (text, help, action) for every row and every live shell."""
        found = []
        for pick in picks(self.fleet):
            go = partial(self.talk_to, pick) if pick.agent else partial(self.focus_row, pick)
            found.append((search_text(pick), "message it" if pick.agent else "select", go))
            if pick.shell:
                text = f"shell {pick.box.name}"
                found.append((text, "a shell inside Harbor", partial(self.open_pick, pick)))
        return found

    def focus_row(self, pick: Pick) -> None:
        self._show_panes(False)
        self.query_one(Dashboard).highlight(pick.key)

    # The target

    def _pick(self) -> Pick | None:
        """In the panes view, the focused pane's sandbox. On the dashboard, the highlighted row."""
        panes = self.query_one(Panes)
        if panes.display and (key := panes.focused_key()):
            return Pick(self._box_by_id(key[0]))
        return self.target

    def _box_by_id(self, box_id: str) -> Box | None:
        return next((box for box, _ in self.fleet if box.id == box_id), None)

    def _box(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.box):
            self.notify(NO_TARGET, severity="warning")
            return None
        return pick

    def _agent(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.agent):
            self.notify("Pick an agent first: highlight its row, or press /.", severity="warning")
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
        """A name, and optionally a ready snapshot to start from."""
        def create(answer: tuple[str, str] | None) -> None:
            if answer:
                name, snapshot = answer
                start = f" from {snapshot}" if snapshot else ""
                self._act(f"Creating {name}{start}", self.boat.create, name, snapshot)
        self.push_screen(NewSandbox(self.snapshots), create)

    def action_snapshots(self) -> None:
        """The Snapshots dialog. `s` in it saves the highlighted sandbox."""
        box = self.target.box if self.target else None
        self.push_screen(SnapshotsScreen(self.snapshots, box))

    def on_snapshots_screen_save(self, message: SnapshotsScreen.Save) -> None:
        self.save_snapshot(message.box, message.name)

    def on_snapshots_screen_delete(self, message: SnapshotsScreen.Delete) -> None:
        self._act(f"Deleted snapshot {message.name}", self._delete_snapshot, message.name)

    def _delete_snapshot(self, name: str) -> None:
        self.boat.delete_snapshot(name)
        self.load_snapshots()

    @work(thread=True, group="snapshot")
    def save_snapshot(self, box: Box, name: str) -> None:
        """Save, then check every 10 s until Boat says ready or failed (it can take minutes)."""
        ok, _ = self._call(self.boat.save_snapshot, box.id, name)
        if not ok:
            return
        self.call_from_thread(self.notify, f"Saving {box.name} as {name}. This can take minutes.")
        for _ in range(SNAPSHOT_CHECKS):
            time.sleep(self.snapshot_every)
            self.load_snapshots()
            status = next((s for s in self.snapshots if s.name == name), None)
            if status and status.status != "saving":
                done = "ready" if status.status == "ready" else f"failed: {status.error}"
                self.call_from_thread(self.notify, f"Snapshot {name} {done}")
                return

    def action_stop(self) -> None:
        """Stop what is highlighted: an agent row stops the agent, a sandbox row the sandbox."""
        if not (p := self._box()):
            return
        if p.agent:
            self._act("Agent stopped", self.boat.interrupt, p.box.id, p.agent.id)
        else:
            self._act(f"Stopping {p.box.name}", self.boat.stop, p.box.id)

    def action_resume(self) -> None:
        """Start what is highlighted: an agent row continues the agent, a sandbox row starts it."""
        if not (p := self._box()):
            return
        if not p.agent:
            self._act(f"Starting {p.box.name}", self.boat.resume, p.box.id)
        elif p.agent.running:
            self.notify("That agent is already working.")
        else:
            self._act("Agent resumed", self.boat.prompt, p.box.id, p.agent, RESUME_PROMPT)

    def action_fork(self) -> None:
        if p := self._box():
            self._act(f"Forking {p.box.name}", self.boat.fork, p.box.id)

    def action_rename(self) -> None:
        if p := self._box():
            self._ask("New name", lambda name: self._act(
                f"Renamed to {name}", self.boat.rename, p.box.id, name), p.box.name)

    def action_delete(self) -> None:
        if (p := self._box()) and p.agent:
            hidden = self.hidden.toggle(p.agent.id)
            self.notify(HIDDEN_NOTE if hidden else "Agent restored.")
            self._show_fleet(self.raw_fleet)
        elif p:
            self._ask(f"Delete {p.box.name} for good? Type {p.box.id} to confirm",
                      lambda typed: self._delete(p, typed))

    def _delete(self, pick: Pick, typed: str) -> None:
        if typed != pick.box.id:
            self.notify("Delete canceled: the id did not match.", severity="warning")
            return
        self._act(f"Deleting {pick.box.name}", self.boat.delete, pick.box.id)

    def action_new_agent(self) -> None:
        """A new agent on the highlighted sandbox: repo, provider, model, prompt."""
        if not (p := self._box()):
            return

        def start(order: Order | None) -> None:
            if order:
                self.last = replace(self.last, provider=order.provider, model=order.model)
                self._act("Agent started", self.boat.start_agent, replace(order, boat=p.box.id))
        form = AgentForm(f"New agent on {p.box.name}", self.last, self.boat.providers, self.repos)
        self.push_screen(form, start)

    def action_prompt(self) -> None:
        if p := self._agent():
            self._ask("Feedback for the agent", lambda text: self._act(
                "Feedback sent", self.boat.prompt, p.box.id, p.agent, text))

    def _waiting(self) -> Pick | None:
        """The highlighted agent, if its turn is over. A working agent gets steered instead."""
        p = self._agent()
        if p and p.agent.running:
            self.notify("It's still working. Steer it with t.", severity="warning")
            return None
        return p

    def action_approve(self) -> None:
        if p := self._waiting():
            self._act("Approved", self.boat.prompt, p.box.id, p.agent, APPROVE)

    def action_deny(self) -> None:
        if p := self._waiting():
            self.push_screen(Ask("Why not? (optional, Enter to skip)"),
                             lambda reason: self._deny(p, reason))

    def _deny(self, pick: Pick, reason: str | None) -> None:
        text = f"{DENY} {reason}" if reason else DENY
        self._act("Denied", self.boat.prompt, pick.box.id, pick.agent, text)

    def action_steer(self) -> None:
        if p := self._agent():
            self._ask("Steer the running turn", lambda text: self._act(
                "Steer sent", self.boat.steer, p.box.id, p.agent.id, text))

    def action_interrupt(self) -> None:
        if p := self._agent():
            self._act("Interrupted", self.boat.interrupt, p.box.id, p.agent.id)

    @work(thread=True)
    def action_shell(self) -> None:
        pick = self.call_from_thread(self._box)
        if not pick:
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Resume it first (r).", severity="warning")
            return
        key = Pick(pick.box).key
        if key in self.query_one(Panes).open:
            self.call_from_thread(self._show_pane, key)
            return
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(self._attach_shell, pick, argv)

    def _ssh_argv(self, pick: Pick) -> list[str]:
        key = self.settings.key
        target = self.boat.ssh(pick.box.id, public_key(key))
        return ssh_command(target, key, pinned=pin(target))

    def _attach_shell(self, pick: Pick, argv: list[str]) -> None:
        key = Pick(pick.box).key
        self.query_one(Panes).add(key, Console(argv, f"shell {pick.box.name}"))
        self._show_pane(key)

    @work(thread=True)
    def action_desktop(self) -> None:
        pick = self.call_from_thread(self._box)
        if not pick:
            return
        ok, url = self._call(self.boat.desktop_url, pick.box.id)
        if ok and url:
            webbrowser.open(url)
        elif ok:
            self.call_from_thread(self.notify, "Nothing to open yet. Try again.")
