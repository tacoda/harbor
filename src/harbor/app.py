"""Harbor: your agents, each with exactly one sandbox.

One screen. The left lists the inbox, every agent, and live events; the right
shows the highlighted agent's results, artifacts, logs, and console. The agent
keys act on the highlighted agent; prompts and steers go in dialogs. `n` starts
an agent, which creates its sandbox, and `x` deletes it. Each sandbox stops
itself after it sits idle (`auto_stop_minutes`), and Harbor resumes it whenever
you need it up.
"""

import shutil
import subprocess
import webbrowser
from collections import deque
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial

from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import Footer, Header, OptionList

from harbor.agent_form import AgentForm, Choices
from harbor.agent_view import AgentDetails
from harbor.boat import Boat
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Box, Order, error_text, snapshot_name_problem
from harbor.dashboard import Dashboard
from harbor.dialogs import Ask, Confirm, ResultScreen
from harbor.environments_view import EnvironmentsScreen
from harbor.find import Navigate
from harbor.hooks_view import HooksScreen
from harbor.inbox import (
    DISMISSED_PATH,
    Item,
    all_items,
    inbox_items,
    load_dismissed,
    save_dismissed,
)
from harbor.live import Gauge, Listener, LiveEvent
from harbor.live_feed import LiveFeed
from harbor.local import pin, public_key, ssh_command
from harbor.logs import LOGS, save_logs
from harbor.snapshots_view import SnapshotsScreen
from harbor.view import Pick, search_text

# The highlighted agent's keys. Those that fit only one state hide in the other.
EVIDENCE_PROMPT = """Gather evidence that your change works, for a reviewer. Save every file \
into ~/harbor-evidence/STAMP/ (create it). Record the desktop while you work: run \
`ascii-record-desktop start ~/harbor-evidence/STAMP/run.mp4` first and \
`ascii-record-desktop stop` when you're done. Then show the change, in the way that fits this \
project:
- a web app: start it, open it in Chrome on the desktop (DISPLAY=:0), and take screenshots of \
what changed;
- a CLI: run the changed commands and save their output as text;
- a TUI or GUI: run it on the desktop and take screenshots;
- an MCP server: call the changed tools and save each request and its response.
Finish with a list of the files and what each one shows."""
AGENT_KEYS = [Binding("p", "prompt", "Prompt"), Binding("t", "steer", "Steer"),
              Binding("i", "stop_agent", "Interrupt"),
              Binding("c", "shell", "Console"), Binding("w", "tab('transcript')", "Transcript"),
              Binding("v", "tab('artifacts')", "Artifacts"),
              Binding("o", "desktop", "Desktop"),
              Binding("b", "snapshot", "Save snapshot"),  # Boat: a saved snapshot
              Binding("u", "uat", "UAT"),
              Binding("e", "evidence", "Evidence"),
              Binding("x", "close_agent", "Delete"),
              Binding("1", "tab('results')", "Results", show=False),
              Binding("2", "tab('transcript')", "Transcript", show=False),
              Binding("3", "tab('artifacts')", "Artifacts", show=False),
              Binding("4", "tab('shell')", "Console", show=False),
              Binding("escape", "back", "Agents", show=False)]
AGENT_ACTIONS = {b.action.partition("(")[0] for b in AGENT_KEYS}
WHEN_WORKING = {"steer", "stop_agent"}
NEED_AGENT = {"prompt"} | WHEN_WORKING


def finished_turn(pick: Pick) -> tuple | None:
    """A key for the agent's turn, once that turn is over."""
    agent = pick.agent
    if not agent or agent.running:
        return None
    return pick.box.id, agent.id, agent.prompts, len(agent.results)


def state_fits(action: str, running: bool) -> bool:
    return running if action in WHEN_WORKING else True


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = {Navigate}  # only Harbor's own commands, none of Textual's system ones
    CSS = """
    #home { height: 1fr; }
    #dashboard { width: 2fr; height: 1fr; }
    #details { width: 3fr; height: 1fr; border: round $panel-lighten-2; }
    #inbox { height: auto; min-height: 3; max-height: 12; border: round $warning; }
    #agents { height: 1fr; border: round $panel-lighten-2; }
    #events { height: 10; border: round $panel-lighten-2; }
    #agent-info { height: 1; padding: 0 1; }
    #tabs { height: 1fr; }
    #tabs OptionList { height: 1fr; border: none; }
    #result { width: 90%; height: 85%; padding: 1 2; background: $panel; border: tall $accent; }
    ResultScreen { align: center middle; }
    Ask, Confirm { align: center middle; }
    #confirm { width: 70; height: auto; padding: 1 2; background: $panel; border: tall $error; }
    #confirm Label { width: 1fr; }
    #confirm .buttons { height: auto; margin-top: 1; align: right middle; }
    #confirm Button { margin-left: 2; }
    #ask { width: 70; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    AgentForm { align: center middle; }
    #agent-form { width: 80; height: auto; padding: 1 2; background: $panel; border: tall $accent; }
    #agent-form #title { text-style: bold; margin-bottom: 1; }
    #agent-form .hint { color: $text-muted; margin-top: 1; }
    """
    BINDINGS = [
        Binding("n", "new_agent", "New agent"),
        Binding("S", "snapshots", "Saved snapshots"),
        Binding("E", "environments", "Environments"),
        Binding("W", "hooks", "Webhooks"),
        Binding("C", "copy", "Copy"),
        Binding("slash", "command_palette", "Find"),
        Binding("q", "quit", "Quit"),
        *AGENT_KEYS,
    ]

    def __init__(self, boat: Boat, settings: Settings, poll_seconds: float = 5.0):
        super().__init__()
        self.boat = boat
        self.settings = settings
        self.poll_seconds = poll_seconds
        # The form remembers your provider, model, and snapshot.
        self.last = Order(prompt="", provider="", snapshot=settings.snapshot or "",
                          environment=settings.environment or "")
        self.repos: list[str] = []  # owner/name, from gh
        self.snapshots: list[str] = []  # names of ready snapshots
        self.environments: list[str] = []  # Boat environment names
        self.events: deque[tuple[datetime, LiveEvent]] = deque(maxlen=200)  # newest first
        self.gauges: dict[str, dict[str, float]] = {}  # sandbox id -> metric -> newest value
        self.live: LiveFeed | None = None
        self.saves: list = []  # (when, Snapshot) for each finished snapshot save
        self.dismissed = load_dismissed(DISMISSED_PATH)
        self.fleet: list[Pick] = []  # one per sandbox, from the last refresh
        self.results: dict[tuple, tuple] = {}  # (agent id, prompts, running) -> its results
        self.saved: set[tuple] = set()  # turns whose logs are already on disk
        self.details = AgentDetails(boat, id="details")  # kept: unmount still needs it

    def compose(self) -> ComposeResult:
        yield Header()
        with Horizontal(id="home"):
            yield Dashboard(id="dashboard")
            yield self.details
        yield Footer()



    def on_mount(self) -> None:
        self.reload()
        self.load_repos()
        self.load_snapshots()
        self.load_environments()
        if self.settings.live_events:
            self.start_live()
        self.set_interval(self.poll_seconds, self.reload)

    def on_unmount(self) -> None:
        if self.live:
            self.live.stop()
        self.details.close_all()

    # Loading

    def _call(self, fn, *args):
        """Run a Boat call in a worker thread. Show failures instead of crashing."""
        try:
            return True, fn(*args)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.call_from_thread(self.notify, error_text(error), title="Harbor", severity="error")
            return False, None

    @work(thread=True, group="environments-names")
    def load_environments(self) -> None:
        ok, found = self._call(self.boat.environments)
        self.environments = [e.name for e in found] if ok else []

    @work(thread=True, group="snapshots-list")
    def load_snapshots(self) -> None:
        ok, found = self._call(self.boat.snapshots)
        self.snapshots = [s.name for s in found if s.status == "ready"] if ok else []

    @work(thread=True, group="repos")
    def load_repos(self) -> None:
        ok, repos = self._call(self.settings.repos)
        self.repos = repos if ok else []

    def _pick_for(self, box: Box) -> Pick:
        """The sandbox with its agent, and every reply that agent wrote."""
        ok, agent = self._call(self.boat.agent_of, box)
        if not (ok and agent):
            return Pick(box)
        turn = (agent.id, agent.prompts, agent.running)
        if turn not in self.results:
            ok, results = self._call(self.boat.results, box.id, agent.id)
            if not ok:
                return Pick(box, agent)
            self.results[turn] = tuple(results)
        return Pick(box, replace(agent, results=self.results[turn]))

    @work(thread=True, exclusive=True, group="load")
    def reload(self) -> None:
        ok, boxes = self._call(self.boat.boxes)
        if ok:
            self.call_from_thread(self._show_fleet, [self._pick_for(box) for box in boxes])

    def _show_fleet(self, fleet: list[Pick]) -> None:
        """New data everywhere: the list, the inbox, and the highlighted agent's details."""
        self.fleet = fleet
        dashboard = self.query_one(Dashboard)
        dashboard.show(fleet, gauges=self.gauges)
        self.refresh_inbox()
        self.save_finished_turns(fleet)
        shown = self.details.target.box.id if self.details.target else None
        self.show_details(shown if self.find(shown) else dashboard.highlighted_box())

    def save_finished_turns(self, fleet: list[Pick]) -> None:
        """Each finished turn's logs go to the local logs folder, once."""
        finished = {turn: pick for pick in fleet if (turn := finished_turn(pick))}
        for turn in finished.keys() - self.saved:
            self.saved.add(turn)
            self.save_logs(finished[turn])

    @work(thread=True, group="save-logs")
    def save_logs(self, pick: Pick) -> None:
        self._call(save_logs, self.boat, pick, LOGS)

    def find(self, box_id: str | None) -> Pick | None:
        return next((p for p in self.fleet if p.box.id == box_id), None)

    def show_details(self, box_id: str | None) -> None:
        self.details.show(self.find(box_id))
        self.refresh_bindings()  # the agent keys follow what it's doing

    def on_dashboard_highlighted(self, message: Dashboard.Highlighted) -> None:
        self.show_details(message.box_id)

    # Live events: pushed by Boat through the tunnel, when the config turns them on

    @work(thread=True, group="live")
    def start_live(self) -> None:
        listener = Listener(lambda event: self.call_from_thread(self.add_event, event),
                            lambda gauges: self.call_from_thread(self.set_gauges, gauges))
        self.live = LiveFeed(self.boat, listener)
        ok, note = self._call(self.live.start)
        if not ok:
            self.live = None
            return
        self.call_from_thread(self.notify, "Live events on.")
        if note:
            self.call_from_thread(self.notify, note, severity="warning")

    def add_event(self, event: LiveEvent) -> None:
        self.events.appendleft((datetime.now(UTC), event))
        self.query_one(Dashboard).show_events(list(self.events))
        self.refresh_inbox()
        self.reload()  # a sandbox changed state

    def set_gauges(self, gauges: list[Gauge]) -> None:
        for gauge in gauges:
            self.gauges.setdefault(gauge.sandbox_id, {})[gauge.name] = gauge.value
        self._show_fleet(self.fleet)

    # The inbox: what needs you, on top of Home

    def refresh_inbox(self) -> None:
        items = inbox_items(self.fleet, self.events, self.saves, self.dismissed)
        self.query_one(Dashboard).show_inbox(items)

    def on_dashboard_acted(self, message: Dashboard.Acted) -> None:
        item = self.query_one(Dashboard).item()
        if not item:
            return
        if message.action == "dismiss":
            self.dismiss(item)
        elif message.action == "open":
            self.open_item(item)
        elif item.box_id and self.open_agent(item.box_id):  # prompt that agent
            self.action_prompt()

    def dismiss(self, item: Item) -> None:
        self.dismissed.add(item.key)
        keep = {i.key for i in all_items(self.fleet, self.events, self.saves)}
        save_dismissed(DISMISSED_PATH, self.dismissed, keep)
        self.refresh_inbox()

    def open_item(self, item: Item) -> None:
        if item.kind == "saved snapshot":
            self.action_snapshots()
        elif item.box_id:
            self.open_agent(item.box_id)

    # The highlighted agent

    def on_dashboard_opened(self, message: Dashboard.Opened) -> None:
        self.open_agent(message.pick.box.id)

    def open_agent(self, box_id: str) -> Pick | None:
        """Highlight the agent, show its details, and move the cursor into its results."""
        pick = self.find(box_id)
        if pick is None:
            return None
        while len(self.screen_stack) > 1:
            self.pop_screen()
        self.query_one(Dashboard).select(box_id)
        self.show_details(box_id)
        self.details.focus_results()
        return pick

    def action_back(self) -> None:
        """From the details back to the agent list."""
        self.query_one("#agents", OptionList).focus()

    def action_tab(self, tab: str) -> None:
        self.details.action_tab(tab)

    def check_action(self, action: str, parameters: tuple) -> bool | None:
        """Agent keys work on Home only, on a highlighted agent, in the state they fit."""
        if action not in AGENT_ACTIONS:
            return True
        return self.screen is self.screen_stack[0] and self.fits(action)

    def fits(self, action: str) -> bool:
        """Whether this key makes sense for the highlighted agent right now."""
        target = self.details.target
        if not target:
            return False
        if not target.agent:
            return action not in NEED_AGENT
        return state_fits(action, target.agent.running)

    def agent_commands(self) -> list[tuple[str, str, object]]:
        """The highlighted agent's keys, as palette commands: only the ones that fit."""
        found = []
        for binding in AGENT_KEYS:
            name, _, arg = binding.action.partition("(")
            if binding.show and self.fits(name):
                go = getattr(self, f"action_{name}")
                run = partial(go, arg.strip("')")) if arg else go
                found.append((binding.description.lower(), f"highlighted agent ({binding.key})",
                              run))
        return found

    def entries(self) -> list[tuple[str, str, object]]:
        """What search offers: the highlighted agent's commands, the global commands,
        every agent, and a console for every agent whose sandbox is up."""
        found = self.agent_commands()
        found += [("new agent", "start an agent with its own sandbox (n)", self.action_new_agent),
                  ("saved snapshots", "list, delete, and start agents from saved snapshots (S)",
                   self.action_snapshots),
                  ("environments", "variables, secret files, and what Boat passes in (E)",
                   self.action_environments),
                  ("webhooks", "webhooks and the OTel export (W)", self.action_hooks)]
        for pick in self.fleet:
            text = search_text(pick) if pick.agent else f"sandbox {pick.box.name}"
            found.append((text, "open", partial(self.open_agent, pick.box.id)))
            if pick.shell:
                found.append((f"console {pick.box.name}", "a console inside Harbor",
                              partial(self.open_shell, pick.box.id)))
        return found

    def open_shell(self, box_id: str) -> None:
        if self.open_agent(box_id):
            self.call_after_refresh(self.action_shell)

    def action_copy(self) -> None:
        """Copy what's in front of you: a reply, an artifact, a log, or a sandbox id."""
        if hasattr(self.screen, "copy_text"):
            source = self.screen
        elif self.details.has_focus_within:
            source = self.details
        else:
            source = self.query_one(Dashboard)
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
        """The highlighted agent, with its sandbox."""
        return self.details.target

    def _agent(self) -> Pick | None:
        pick = self._pick()
        return pick if pick and pick.agent else None

    def _ask(self, question: str, then, value: str = "") -> None:
        self.push_screen(Ask(question, value), lambda answer: answer and then(answer))

    @work(thread=True)
    def _act(self, done: str, fn, *args) -> None:
        ok, _ = self._call(fn, *args)
        if ok:
            self.call_from_thread(self.notify, done)
            self.call_from_thread(self.reload)

    def action_hooks(self) -> None:
        self.push_screen(HooksScreen())

    def action_environments(self) -> None:
        self.push_screen(EnvironmentsScreen())

    def action_snapshots(self) -> None:
        self.push_screen(SnapshotsScreen({p.box.id: p.box.name for p in self.fleet}))

    def action_new_agent(self, snapshot: str | None = None) -> None:
        """A new agent, with its own new sandbox: repo, provider, model, prompt."""
        def start(order: Order | None) -> None:
            if order:
                order = replace(order, setup=self.settings.commands_for(order.repo).setup)
                self.last = replace(self.last, provider=order.provider, model=order.model,
                                    snapshot=order.snapshot, environment=order.environment)
                self.notify("Starting an agent. Its sandbox is being made, which takes a moment.")
                self._act("Agent started", self.boat.start_agent, order,
                          self.settings.auto_stop_seconds)
        choices = Choices(self.boat.providers, self.repos, self.snapshots, self.environments)
        last = replace(self.last, snapshot=snapshot) if snapshot else self.last
        form = AgentForm("New agent", last, choices)
        self.push_screen(form, start)

    def action_stop_agent(self) -> None:
        if p := self._agent():
            self._act("Agent interrupted", self.boat.interrupt, p.box.id, p.agent.id)

    def action_prompt(self) -> None:
        """A follow-up prompt, in a dialog. Resumes the sandbox if it's stopped."""
        if p := self._agent():
            self._ask(f"Prompt for {p.box.name}", lambda text: self._act(
                "Prompt sent", self._resume_and_prompt, p, text))

    def action_steer(self) -> None:
        """Steer the turn that's running, in a dialog."""
        if p := self._agent():
            self._ask(f"Steer {p.box.name}'s running turn", lambda text: self._act(
                "Steer sent", self.boat.steer, p.box.id, p.agent.id, text))

    @work(thread=True)
    def action_close_agent(self) -> None:
        """Close the agent: its sandbox is deleted, and with it anything not pushed."""
        pick = self.call_from_thread(self._pick)
        if not pick:
            return
        changed = []
        if pick.box.live:
            ok, items = self._call(self.boat.artifacts, pick.box.id)
            changed = [a.title for a in items if a.kind == "diff"] if ok else []
        warning = f"\n\nUnpushed changes in: {', '.join(changed)}." if changed else ""
        question = f"Delete this agent's sandbox {pick.box.name}? It's gone for good.{warning}"
        dialog = Confirm(question, "Delete sandbox")
        self.call_from_thread(self.push_screen, dialog, lambda yes: yes and self._close(pick))

    def _close(self, pick: Pick) -> None:
        self._act(f"Deleting {pick.box.name}. Its logs are in {LOGS / pick.box.name}",
                  self._save_then_delete, pick)
        self.details.forget(pick.box.id)

    def _save_then_delete(self, pick: Pick) -> None:
        """Deleting a sandbox erases its session at Boat, so its logs are saved first."""
        if pick.agent:
            save_logs(self.boat, pick, LOGS)
        self.boat.delete(pick.box.id)

    @work(thread=True)
    def action_shell(self) -> None:
        """The Shell tab: ssh into the agent's sandbox, inside Harbor. Resumes it first."""
        pick, view = self.call_from_thread(lambda: (self._pick(), self.details))
        if not pick:
            return
        if view.console():
            self.call_from_thread(view.show_shell)
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Resuming its sandbox…")
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(view.attach, pick.box.id, Console(argv, f"console {pick.box.name}"))

    def _ssh_argv(self, pick: Pick) -> list[str]:
        self.boat.wake(pick.box.id)
        key = self.settings.key
        target = self.boat.ssh(pick.box.id, public_key(key))
        return ssh_command(target, key, pinned=pin(target))

    def action_snapshot(self) -> None:
        """Save the agent's sandbox under a name, so new agents can start from it."""
        if not (pick := self._pick()):
            return
        question = ("Save this sandbox as a saved snapshot. It keeps everything on its disk "
                    "(files, cloned repos) and its env. Name:")
        self._ask(question, partial(self._save_snapshot, pick), self.settings.snapshot or "base")

    def _save_snapshot(self, pick: Pick, name: str) -> None:
        if problem := snapshot_name_problem(name):
            self.notify(problem, severity="error")
            return
        self.notify(f"Saving {name}. This can take minutes; Harbor says when it's done.")
        self._wait_for_snapshot(pick.box.id, name)

    @work(thread=True, group="snapshots")
    def _wait_for_snapshot(self, sandbox_id: str, name: str) -> None:
        ok, _ = self._call(self.boat.save_snapshot, sandbox_id, name)
        ok, snapshot = self._call(self.boat.wait_snapshot, name) if ok else (False, None)
        if not ok:
            return
        self.call_from_thread(self.record_save, snapshot)
        if snapshot.status == "ready":
            self.call_from_thread(self.notify, f"Saved snapshot {name} is ready.")
            self.call_from_thread(self.load_snapshots)
        else:
            self.call_from_thread(self.notify, f"Saved snapshot {name} failed: {snapshot.error}",
                                  severity="error")

    @work(thread=True)
    def action_desktop(self) -> None:
        """Open the agent's sandbox desktop in the browser. Resumes it first."""
        pick = self.call_from_thread(self._pick)
        if not pick:
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Resuming its sandbox…")
        ok, url = self._call(self._desktop_url, pick)
        if ok and url:
            webbrowser.open(url)
        elif ok:
            self.call_from_thread(self.notify, "Nothing to open yet. Try again.")

    def action_uat(self) -> None:
        """Serve the highlighted agent's repo for UAT, with the repo's own serve command."""
        if not (pick := self._pick()):
            return
        repo = pick.box.labels.get("harbor/repo", "")
        commands = self.settings.commands_for(repo)
        if not commands.servable:
            self.notify(f'Add serve and port under [repo."{repo or "owner/name"}"] in the config.',
                        severity="warning")
            return
        self.notify("Serving for UAT…")
        self._serve(pick, Order(prompt="", provider="", repo=repo).folder, commands)

    @work(thread=True, group="uat")
    def _serve(self, pick: Pick, folder: str, commands) -> None:
        ok, url = self._call(self._wake_and_serve, pick.box.id, folder, commands)
        if ok:
            text = (f"{url}\n\nThe URL carries a token: anyone holding all of it can open the "
                    "app, so share it only with your testers. Press C to copy it.")
            self.call_from_thread(self.push_screen, ResultScreen(f"UAT: {pick.box.name}", text))

    def _wake_and_serve(self, box_id: str, folder: str, commands) -> str:
        self.boat.wake(box_id)
        return self.boat.serve(box_id, folder, commands.serve, commands.port)

    def action_evidence(self) -> None:
        """Show the change working: the repo's own evidence command, or else the agent."""
        if not (pick := self._pick()):
            return
        repo = pick.box.labels.get("harbor/repo", "")
        command = self.settings.commands_for(repo).evidence
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        if command:
            self.notify("Gathering evidence. The Artifacts tab lists it when it's done.")
            folder = Order(prompt="", provider="", repo=repo).folder
            self._act("Evidence saved. See the Artifacts tab.", self._resume_and_run_evidence,
                      pick.box.id, folder, command, stamp)
        elif pick.agent and not pick.agent.running:
            self._act("Asked the agent for evidence", self._resume_and_prompt, pick,
                      EVIDENCE_PROMPT.replace("STAMP", stamp))
        else:
            self.notify("It's working. Ask for evidence when its turn ends, or add an evidence "
                        f'command under [repo."{repo or "owner/name"}"].', severity="warning")

    def _resume_and_run_evidence(self, box_id: str, folder: str, command: str, stamp: str):
        self.boat.wake(box_id)
        return self.boat.evidence(box_id, folder, command, stamp)

    def _resume_and_prompt(self, pick: Pick, text: str) -> None:
        self.boat.wake(pick.box.id)
        self.boat.prompt(pick.box.id, pick.agent, text)

    def record_save(self, snapshot) -> None:
        self.saves.append((datetime.now(UTC), snapshot))
        self.refresh_inbox()

    def _desktop_url(self, pick: Pick) -> str | None:
        self.boat.wake(pick.box.id)
        return self.boat.desktop_url(pick.box.id)
