"""Harbor: your agents, each with exactly one sandbox.

Home lists every agent. `n` starts one, which creates its sandbox; `Enter` opens
an agent's view (results, artifacts, logs, and a shell, with a message bar).
Closing an agent deletes its sandbox. Each sandbox stops itself after it sits
idle (`auto_stop_minutes`), and Harbor wakes it whenever you need it up.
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
from textual.command import CommandPalette
from textual.widgets import Footer, Header

from harbor.agent_form import AgentForm, Choices
from harbor.agent_view import AgentScreen
from harbor.boat import Boat
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Box, Order, error_text, snapshot_name_problem
from harbor.dashboard import Dashboard
from harbor.dialogs import Ask, Confirm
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
from harbor.snapshots_view import SnapshotsScreen
from harbor.view import Pick, search_text

APPROVE = "Approved. Go ahead."
DENY = "Denied. Don't do that."
RESUME_PROMPT = "Continue where you left off."


class Harbor(App):
    TITLE = "Harbor"
    COMMANDS = App.COMMANDS | {Navigate}
    CSS = """
    #dashboard { height: 1fr; }
    #metrics { height: 5; }
    .metric { width: 1fr; height: 5; border: round $panel-lighten-2; text-align: center;
              content-align: center middle; }
    #inbox { height: auto; max-height: 12; border: round $warning; }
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
        Binding("S", "snapshots", "Snapshots"),
        Binding("E", "environments", "Environments"),
        Binding("W", "hooks", "Webhooks"),
        Binding("C", "copy", "Copy"),
        Binding("slash", "command_palette", "Find"),
        Binding("g", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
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
        self.views: dict[str, AgentScreen] = {}  # sandbox id -> its agent's view, kept

    def compose(self) -> ComposeResult:
        yield Header()
        yield Dashboard(id="dashboard")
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
        for view in self.views.values():
            view.close()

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
        """New data everywhere: Home, and every agent view."""
        self.fleet = fleet
        self.query_one(Dashboard).show(fleet, gauges=self.gauges)
        self.refresh_inbox()
        for pick in fleet:
            if view := self.views.get(pick.box.id):
                view.update(pick)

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
        elif pick := self._answerable(item):
            {"approve": self.approve, "deny": self.deny, "feedback": self.feedback}[
                message.action](pick)

    def _answerable(self, item: Item) -> Pick | None:
        """Only a finished turn has an agent to answer."""
        turn_over = item.kind in ("asks", "waiting")
        pick = next((p for p in self.fleet if p.box.id == item.box_id), None) if turn_over else None
        if pick:
            return pick
        self.notify("Nothing to answer there. x dismisses it.", severity="warning")
        return None

    def action_next_inbox(self) -> None:
        """Open the next agent with something in the inbox."""
        here = self._pick()
        current = here.box.id if here else None
        found = next((i for i in self.query_one(Dashboard).items
                      if i.box_id and i.box_id != current), None)
        if found:
            self.open_agent(found.box_id)
        else:
            self.notify("Nothing else in the inbox.")

    def dismiss(self, item: Item) -> None:
        self.dismissed.add(item.key)
        keep = {i.key for i in all_items(self.fleet, self.events, self.saves)}
        save_dismissed(DISMISSED_PATH, self.dismissed, keep)
        self.refresh_inbox()

    def open_item(self, item: Item) -> None:
        if item.kind == "snapshot":
            self.action_snapshots()
        elif item.box_id:
            self.open_agent(item.box_id)

    # Screens

    def on_dashboard_opened(self, message: Dashboard.Opened) -> None:
        self.open_agent(message.pick.box.id)

    def open_agent(self, box_id: str) -> AgentScreen | None:
        """Open an agent's view, made once and kept, so its shell lives while you're away."""
        pick = next((p for p in self.fleet if p.box.id == box_id), None)
        if pick is None:
            return None
        if box_id not in self.views:
            self.views[box_id] = AgentScreen(pick, self.boat)
            self.install_screen(self.views[box_id], name=f"agent-{box_id}")
        while len(self.screen_stack) > 1:
            self.pop_screen()
        self.push_screen(f"agent-{box_id}")
        return self.views[box_id]

    def entries(self) -> list[tuple[str, str, object]]:
        """What search offers: the commands for the agent on screen, the global commands,
        every agent, and a shell for every agent whose sandbox is up."""
        under = self.screen_stack[-2] if isinstance(self.screen, CommandPalette) else self.screen
        found = under.commands() if isinstance(under, AgentScreen) else []
        found += [("new agent", "start an agent with its own sandbox (n)", self.action_new_agent),
                  ("refresh", "fetch everything again (g)", self.action_refresh),
                  ("snapshots", "list, delete, and start agents from snapshots (S)",
                   self.action_snapshots),
                  ("environments", "variables, secret files, and what Boat passes in (E)",
                   self.action_environments),
                  ("webhooks", "webhooks and the OTel export (W)", self.action_hooks)]
        for pick in self.fleet:
            text = search_text(pick) if pick.agent else f"sandbox {pick.box.name}"
            found.append((text, "open", partial(self.open_agent, pick.box.id)))
            if pick.shell:
                found.append((f"shell {pick.box.name}", "a shell inside Harbor",
                              partial(self.open_shell, pick.box.id)))
        return found

    def open_shell(self, box_id: str) -> None:
        if self.open_agent(box_id):
            self.call_after_refresh(self.action_shell)

    def action_copy(self) -> None:
        """Copy what the screen is showing: a reply, an artifact, a log, or an id."""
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
        """The agent on screen, with its sandbox. Home has none."""
        return self.screen.target if isinstance(self.screen, AgentScreen) else None

    def _agent(self) -> Pick | None:
        pick = self._pick()
        return pick if pick and pick.agent else None

    def _waiting(self) -> Pick | None:
        """The agent on screen, if its turn is over. A working agent gets steered instead."""
        p = self._agent()
        if p and p.agent.running:
            self.notify("It's still working. Steer it with t.", severity="warning")
            return None
        return p

    # Doing things

    def _ask(self, question: str, then, value: str = "") -> None:
        self.push_screen(Ask(question, value), lambda answer: answer and then(answer))

    @work(thread=True)
    def _act(self, done: str, fn, *args) -> None:
        ok, _ = self._call(fn, *args)
        if ok:
            self.call_from_thread(self.notify, done)
            self.call_from_thread(self.reload)

    def _tell(self, done: str, pick: Pick, text: str) -> None:
        """Send the agent a message, waking its sandbox first if it's asleep."""
        self._act(done, self._wake_and_prompt, pick, text)

    def _wake_and_prompt(self, pick: Pick, text: str) -> None:
        self.boat.wake(pick.box.id)
        self.boat.prompt(pick.box.id, pick.agent, text)

    def action_refresh(self) -> None:
        self.reload()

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
            self._act("Agent stopped", self.boat.interrupt, p.box.id, p.agent.id)

    def action_continue_agent(self) -> None:
        if p := self._waiting():
            self._tell("Agent continued", p, RESUME_PROMPT)

    def action_prompt(self) -> None:
        if p := self._agent():
            self.feedback(p)

    def action_approve(self) -> None:
        if p := self._waiting():
            self.approve(p)

    def action_deny(self) -> None:
        if p := self._waiting():
            self.deny(p)

    def feedback(self, p: Pick) -> None:
        self._ask("Feedback for the agent", lambda text: self._tell("Feedback sent", p, text))

    def approve(self, p: Pick) -> None:
        self._tell("Approved", p, APPROVE)

    def deny(self, p: Pick) -> None:
        self.push_screen(Ask("Why not? (optional, Enter to skip)"),
                         lambda reason: self._tell("Denied", p, f"{DENY} {reason or ''}".strip()))

    def action_steer(self) -> None:
        if p := self._agent():
            self._ask("Steer the running turn", lambda text: self._act(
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
        question = f"Close this agent? Its sandbox {pick.box.name} is deleted for good.{warning}"
        dialog = Confirm(question, "Close agent")
        self.call_from_thread(self.push_screen, dialog, lambda yes: yes and self._close(pick))

    def _close(self, pick: Pick) -> None:
        self._act(f"Closed. Deleting {pick.box.name}", self.boat.delete, pick.box.id)
        self.pop_screen()
        self.uninstall_screen(f"agent-{pick.box.id}")
        self.views.pop(pick.box.id).close()

    @work(thread=True)
    def action_shell(self) -> None:
        """The Shell tab: ssh into the agent's sandbox, inside Harbor. Wakes it first."""
        pick, view = self.call_from_thread(lambda: (self._pick(), self.screen))
        if not pick:
            return
        if view.console():
            self.call_from_thread(view.show_shell)
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Waking its sandbox…")
        ok, argv = self._call(self._ssh_argv, pick)
        if ok:
            self.call_from_thread(view.attach, Console(argv, f"shell {pick.box.name}"))

    def _ssh_argv(self, pick: Pick) -> list[str]:
        self.boat.wake(pick.box.id)
        key = self.settings.key
        target = self.boat.ssh(pick.box.id, public_key(key))
        return ssh_command(target, key, pinned=pin(target))

    def action_snapshot(self) -> None:
        """Save the agent's sandbox under a name, so new agents can start from it."""
        if not (pick := self._pick()):
            return
        question = ("Save this sandbox as a snapshot. It keeps everything on its disk "
                    "(files, cloned repos) and its env. Name:")
        self._ask(question, partial(self._save_snapshot, pick), self.settings.snapshot or "base")

    def _save_snapshot(self, pick: Pick, name: str) -> None:
        if problem := snapshot_name_problem(name):
            self.notify(problem, severity="error")
            return
        self.notify(f"Saving snapshot {name}. This can take minutes; Harbor says when it's done.")
        self._wait_for_snapshot(pick.box.id, name)

    @work(thread=True, group="snapshots")
    def _wait_for_snapshot(self, sandbox_id: str, name: str) -> None:
        ok, _ = self._call(self.boat.save_snapshot, sandbox_id, name)
        ok, snapshot = self._call(self.boat.wait_snapshot, name) if ok else (False, None)
        if not ok:
            return
        self.call_from_thread(self.record_save, snapshot)
        if snapshot.status == "ready":
            self.call_from_thread(self.notify, f"Snapshot {name} is ready.")
            self.call_from_thread(self.load_snapshots)
        else:
            self.call_from_thread(self.notify, f"Snapshot {name} failed: {snapshot.error}",
                                  severity="error")

    @work(thread=True)
    def action_desktop(self) -> None:
        """Open the agent's sandbox desktop in the browser. Wakes it first."""
        pick = self.call_from_thread(self._pick)
        if not pick:
            return
        if not pick.box.live:
            self.call_from_thread(self.notify, "Waking its sandbox…")
        ok, url = self._call(self._desktop_url, pick)
        if ok and url:
            webbrowser.open(url)
        elif ok:
            self.call_from_thread(self.notify, "Nothing to open yet. Try again.")

    def record_save(self, snapshot) -> None:
        self.saves.append((datetime.now(UTC), snapshot))
        self.refresh_inbox()

    def _desktop_url(self, pick: Pick) -> str | None:
        self.boat.wake(pick.box.id)
        return self.boat.desktop_url(pick.box.id)
