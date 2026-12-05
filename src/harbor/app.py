"""Harbor: Home, then a sandbox's view, then an agent's view. Escape steps back.

Home is a global view: four numbers and one line per sandbox. A sandbox's view
holds its agents and a shell, and its keys act on the sandbox. An agent's view
holds its results and artifacts with a message bar, and its keys act on the agent.
"""

import shutil
import subprocess
import webbrowser
from dataclasses import replace
from functools import partial

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Header, Input, Label

from harbor.agent_form import AgentForm
from harbor.agent_view import AgentScreen
from harbor.boat import Boat
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Agent, Box, Order, error_text
from harbor.dashboard import Dashboard
from harbor.find import Navigate
from harbor.local import Hidden, pin, public_key, ssh_command
from harbor.sandbox_view import SandboxScreen
from harbor.view import Pick, picks, search_text

NO_TARGET = "Open a sandbox first: Enter on its row, or press / to search."
APPROVE = "Approved. Go ahead."
DENY = "Denied. Don't do that."
RESUME_PROMPT = "Continue where you left off."
HIDDEN_NOTE = "Removed from Harbor; it still exists on Boat. h shows hidden agents."
# Which keys work on which screen. Home takes none of these; s, r, and x mean the
# sandbox in its view and the agent in the agent's view.
SANDBOX_ACTIONS = {"new_agent", "stop", "resume", "fork", "rename", "delete", "shell", "desktop",
                   "toggle_hidden"}
AGENT_ACTIONS = {"approve", "deny", "prompt", "steer", "interrupt", "stop", "resume", "delete",
                 "artifacts"}
SCOPED = SANDBOX_ACTIONS | AGENT_ACTIONS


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


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = App.COMMANDS | {Navigate}
    CSS = """
    #dashboard { height: 1fr; }
    #metrics { height: 5; }
    .metric { width: 1fr; height: 5; border: round $panel-lighten-2; text-align: center;
              content-align: center middle; }
    #sandboxes { height: 1fr; border: round $panel-lighten-2; }
    #box-info { height: 1; padding: 0 1; }
    #tabs { height: 1fr; }
    #tabs OptionList { height: 1fr; border: none; }
    #result { width: 90%; height: 85%; padding: 1 2; background: $panel; border: tall $accent; }
    ResultScreen { align: center middle; }
    Ask { align: center middle; }
    #ask { width: 70; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    AgentForm { align: center middle; }
    #agent-form { width: 80; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    #agent-form #title { text-style: bold; margin-bottom: 1; }
    #agent-form .hint { color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("n", "new_sandbox", "New sandbox"),
        Binding("a", "new_agent", "Agent"),
        Binding("r", "resume", "Start"),
        Binding("s", "stop", "Stop"),
        Binding("y", "approve", "Approve"),
        Binding("d", "deny", "Deny"),
        Binding("p", "prompt", "Feedback"),
        Binding("t", "steer", "Steer"),
        Binding("i", "interrupt", "Interrupt"),
        Binding("c", "shell", "Shell"),
        Binding("v", "artifacts", "Artifacts"),
        Binding("f", "fork", "Fork"),
        Binding("e", "rename", "Rename"),
        Binding("x", "delete", "Delete"),
        Binding("o", "desktop", "Desktop"),
        Binding("h", "toggle_hidden", "Hidden"),
        Binding("C", "copy", "Copy"),
        Binding("slash", "command_palette", "Find"),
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
        self.fleet: list = []  # [(box, [agent])] from the last refresh
        self.results: dict[tuple, tuple] = {}  # (agent id, prompts, running) -> its results
        self.views: dict[str, SandboxScreen] = {}  # box id -> its view, kept while you're away

    def compose(self) -> ComposeResult:
        yield Header()
        yield Dashboard(id="dashboard")
        yield Footer()

    def on_mount(self) -> None:
        self.reload()
        self.load_repos()
        self.set_interval(self.poll_seconds, self.reload)

    def on_unmount(self) -> None:
        for view in self.views.values():
            view.close()

    def check_action(self, action: str, parameters: tuple) -> bool:
        """A key works, and shows in the footer, only on the screen it belongs to."""
        if action not in SCOPED:
            return True
        if isinstance(self.screen, AgentScreen):
            return action in AGENT_ACTIONS
        return isinstance(self.screen, SandboxScreen) and action in SANDBOX_ACTIONS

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

    def _agents_of(self, box: Box) -> list[Agent]:
        if not box.live:
            return []
        ok, agents = self._call(self.boat.agents, box.id)
        return [self._with_results(box, agent) for agent in agents] if ok else []

    def _with_results(self, box: Box, agent: Agent) -> Agent:
        """The agent with every reply it wrote. Fetched again only when its turn changes."""
        turn = (agent.id, agent.prompts, agent.running)
        if turn not in self.results:
            ok, results = self._call(self.boat.results, box.id, agent.id)
            if not ok:
                return agent
            self.results[turn] = tuple(results)
        return replace(agent, results=self.results[turn])

    @work(thread=True, exclusive=True, group="load")
    def reload(self) -> None:
        ok, boxes = self._call(self.boat.boxes)
        if ok:
            self.call_from_thread(self._show_fleet, [(box, self._agents_of(box)) for box in boxes])

    def _show_fleet(self, fleet) -> None:
        """New data everywhere: Home, every sandbox view, and an open agent view."""
        self.raw_fleet = fleet
        self.fleet = [(box, self._visible(agents)) for box, agents in fleet]
        self.query_one(Dashboard).show(self.fleet)
        self._refresh_sandbox_views()
        self._refresh_agent_views()

    def _visible(self, agents: list[Agent]) -> list[Agent]:
        return [a for a in agents if self.show_hidden or a.id not in self.hidden]

    def _refresh_sandbox_views(self) -> None:
        hidden = {pick.key: "⊘ hidden" for pick in picks(self.fleet)
                  if pick.agent and pick.agent.id in self.hidden}
        for box, agents in self.fleet:
            if view := self.views.get(box.id):
                view.update(box, agents, hidden)

    def _refresh_agent_views(self) -> None:
        fresh = {pick.key: pick for pick in picks(self.fleet)}
        for screen in self.screen_stack:
            if isinstance(screen, AgentScreen) and screen.target.key in fresh:
                screen.update(fresh[screen.target.key])

    def action_toggle_hidden(self) -> None:
        self.show_hidden = not self.show_hidden
        self.notify("Showing hidden agents." if self.show_hidden else "Hiding hidden agents.")
        self._show_fleet(self.raw_fleet)

    # Screens

    def on_dashboard_opened(self, message: Dashboard.Opened) -> None:
        self.open_sandbox(message.box.id)

    def open_sandbox(self, box_id: str, tab: str = "agents", agent_id: str | None = None):
        """Open a sandbox's view, made once and kept, so its shell lives while you're away."""
        box, agents = next(((b, a) for b, a in self.fleet if b.id == box_id), (None, []))
        if box is None:
            return None
        if box_id not in self.views:
            self.views[box_id] = SandboxScreen(box, agents)
            self.install_screen(self.views[box_id], name=f"sandbox-{box_id}")
        while len(self.screen_stack) > 1:
            self.pop_screen()
        self.push_screen(f"sandbox-{box_id}")
        view = self.views[box_id]
        self.call_after_refresh(view.show_tab, tab)
        agent = next((a for a in agents if a.id == agent_id), None)
        if agent:
            self.open_agent(Pick(box, agent))
        return view

    def on_sandbox_screen_agent_opened(self, message: SandboxScreen.AgentOpened) -> None:
        self.open_agent(message.pick)

    def open_agent(self, pick: Pick) -> None:
        self.push_screen(AgentScreen(pick, self.boat))

    def entries(self) -> list[tuple[str, str, object]]:
        """What search offers: (text, help, action) for every sandbox, agent, and live shell."""
        found = []
        for pick in picks(self.fleet):
            agent_id = pick.agent.id if pick.agent else None
            go = partial(self.open_sandbox, pick.box.id, "agents", agent_id)
            found.append((search_text(pick), "open", go))
            if pick.shell:
                go = partial(self.open_shell, pick.box.id)
                found.append((f"shell {pick.box.name}", "a shell inside Harbor", go))
        return found

    def open_shell(self, box_id: str) -> None:
        if self.open_sandbox(box_id):
            self.call_after_refresh(self.action_shell)

    def action_copy(self) -> None:
        """Copy what the screen is showing: a reply, an artifact, or an id."""
        source = self.screen if hasattr(self.screen, "copy_text") else self.query_one(Dashboard)
        text = source.copy_text()
        if not text:
            self.notify("Nothing to copy here.", severity="warning")
            return
        self.copy_to_clipboard(text)  # the terminal's clipboard (OSC 52), where it works
        if shutil.which("pbcopy"):  # macOS, in any terminal
            subprocess.run(["pbcopy"], input=text, text=True, check=False)
        self.notify(f"Copied {len(text)} characters.")

    # The target

    def _pick(self) -> Pick | None:
        """What the screen is about: a sandbox, or an agent. Home has none."""
        on_a_view = isinstance(self.screen, SandboxScreen | AgentScreen)
        return self.screen.target if on_a_view else None

    def _box(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.box):
            self.notify(NO_TARGET, severity="warning")
            return None
        return pick

    def _agent(self) -> Pick | None:
        pick = self._pick()
        if not (pick and pick.agent):
            self.notify("Highlight an agent first.", severity="warning")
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
            if hidden:
                self.pop_screen()  # back to the sandbox, where it no longer shows
            self._show_fleet(self.raw_fleet)
        elif p:
            self._ask(f"Delete {p.box.name} for good? Type {p.box.id} to confirm",
                      lambda typed: self._delete(p, typed))

    def _delete(self, pick: Pick, typed: str) -> None:
        if typed != pick.box.id:
            self.notify("Delete canceled: the id did not match.", severity="warning")
            return
        self._act(f"Deleting {pick.box.name}", self.boat.delete, pick.box.id)
        self.pop_screen()  # its view goes with it
        self.uninstall_screen(f"sandbox-{pick.box.id}")
        self.views.pop(pick.box.id).close()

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
        """The Shell tab: ssh into the sandbox, inside Harbor. One shell per sandbox."""
        pick, view = self.call_from_thread(lambda: (self._box(), self.screen))
        if not pick:
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Start it first (r).", severity="warning")
            return
        if view.console():
            self.call_from_thread(view.show_shell)
            return
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(view.attach, Console(argv, f"shell {pick.box.name}"))

    def _ssh_argv(self, pick: Pick) -> list[str]:
        key = self.settings.key
        target = self.boat.ssh(pick.box.id, public_key(key))
        return ssh_command(target, key, pinned=pin(target))

    def action_artifacts(self) -> None:
        if (p := self._box()) and not p.box.live:
            self.notify("Start it first (r).", severity="warning")
        elif p:
            self.screen.show_tab("artifacts")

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
