"""The highlighted agent's details, beside the agent list on Home.

Results, artifacts, logs, and a console on its sandbox. The details follow the
list's cursor. Each agent keeps its own console while you move
around, so a console you opened is still there when you come back. Anything that
needs the sandbox up (messaging, the shell, artifacts) wakes it first.
"""

from datetime import UTC, datetime

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import OptionList, RichLog, Static, TabbedContent, TabPane
from textual.worker import get_current_worker

from harbor.artifacts_pane import ArtifactsPane
from harbor.boat import Boat
from harbor.console import Console
from harbor.core import Line, error_text, state_word
from harbor.dashboard import fill, load_text, result_rows, status
from harbor.dialogs import ResultScreen
from harbor.view import Pick, render_line

SHELL_HINT = "Press c for a console on this agent's sandbox. ctrl+] leaves it; it keeps running."
NO_AGENT = "Start an agent with n, or select one in Agents or the Inbox."


def info(pick: Pick, load: str = "") -> Text:
    box, agent = pick.box, pick.agent
    model = f"  model {agent.model}" if agent and agent.model else ""
    repo = box.labels.get("harbor/repo", "")
    snapshot = box.labels.get("harbor/snapshot")
    environment = box.labels.get("harbor/environment")
    origin = (f"  from saved snapshot {snapshot}" if snapshot else "") + (
        f"  env {environment}" if environment else "")
    return Text.assemble(status(pick, datetime.now(UTC)), "  ",
                         ((agent.harness if agent else "") or "", "bold"),
                         (f"{model}  {repo}  sandbox {box.name} ({state_word(box.state)}){origin}", "dim"),
                         (f"  {load}" if load else "", "cyan"))


def task_of(pick: Pick) -> str:
    agent = pick.agent
    return pick.box.labels.get("harbor/task") or (agent.preview if agent else "") or pick.box.name


class SessionView(RichLog):
    """An agent's session, loaded whole, then streamed while its sandbox runs.

    The Transcript shows what the agent did; the Agent log (outputs=True) adds what each
    tool returned. A stopped sandbox streams nothing, so this never resumes one.
    """

    def __init__(self, boat: Boat, outputs: bool = False, **kwargs):
        super().__init__(wrap=True, **kwargs)
        self.boat, self.outputs = boat, outputs
        self.entries: dict[str, Line] = {}  # keyed by event, or by message while it streams
        self.box: str | None = None  # the sandbox this view is following

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.entries.values())

    def reset(self, box: str | None) -> None:
        self.box = box
        self.show({})

    @work(thread=True, exclusive=True, group="session")
    def load(self, pick: Pick) -> None:
        if not pick.agent:
            return
        box, agent = pick.box.id, pick.agent.id
        try:
            history = dict(self.boat.events(box, agent, self.outputs))
        except Exception as error:  # noqa: BLE001 - shown, not raised
            history = {"error": Line("error", error_text(error))}
        self.app.call_from_thread(self.show, history)
        if pick.box.live:
            self.stream(box, agent)

    def stream(self, box: str, agent: str) -> None:
        worker = get_current_worker()
        for key, line, replaces in self.boat.follow(box, agent, self.outputs):
            if worker.is_cancelled:
                return
            if self.box != box:
                return  # the cursor moved on; Boat's heartbeat brings us here within 15 s
            self.app.call_from_thread(self.add, key, line, replaces)

    def add(self, key: str, line: Line, replaces: tuple[str, ...]) -> None:
        for old in replaces:
            self.entries.pop(old, None)
        self.entries[key] = line
        self.show(self.entries)

    def show(self, entries: dict[str, Line]) -> None:
        # ponytail: redraws the whole log per change; append-only redraw if long sessions lag
        self.entries = dict(entries)
        self.clear()
        for line in self.entries.values():
            self.write(render_line(line))


class AgentDetails(Vertical):
    def __init__(self, boat: Boat, **kwargs):
        super().__init__(**kwargs)
        self.boat = boat
        self.target: Pick | None = None
        self.consoles: dict[str, Console] = {}  # sandbox id -> its shell, kept while away
        self.replies: list[str] = []
        self.log_text = ""  # the Boat log as plain text, for copying

    def compose(self) -> ComposeResult:
        yield Static(NO_AGENT, id="agent-info")
        with TabbedContent(id="tabs"):
            with TabPane("Results", id="results"):
                yield OptionList(id="result-list")
            with TabPane("Transcript", id="transcript"):
                yield SessionView(self.boat, id="transcript-view")
            with TabPane("Artifacts", id="artifacts"):
                yield ArtifactsPane(None, self.boat, [])
            with TabPane("Boat log", id="logs"):
                yield RichLog(id="log-view", wrap=True)
            with TabPane("Agent log", id="agent-log"):
                yield SessionView(self.boat, outputs=True, id="agent-log-view")
            with TabPane("Console", id="shell"):
                yield Static(SHELL_HINT, id="shell-hint")

    def show(self, pick: Pick | None) -> None:
        """Follow the list: a new agent resets what belongs to the last one."""
        before = self.target.box.id if self.target else None
        if pick is None or pick.box.id != before:
            self.target = pick
            self.switched()
        self.query_one("#tabs").display = pick is not None  # nothing to show until one is picked
        if pick:
            self.update(pick)
        else:
            self.query_one("#agent-info", Static).update(NO_AGENT)

    def switched(self) -> None:
        box = self.target.box if self.target else None
        agents = [self.target.agent] if self.target and self.target.agent else []
        self.query_one(ArtifactsPane).retarget(box, agents)
        self.show_logs([])
        for view in self.query(SessionView):
            view.reset(box.id if box else None)
        for box_id, console in self.consoles.items():
            console.display = bool(box) and box_id == box.id
        self.query_one("#shell-hint").display = not self.console()
        self.reload_tab()

    def update(self, pick: Pick) -> None:
        """Fresh data for the agent already shown."""
        self.target = pick
        load = load_text(getattr(self.app, "gauges", {}).get(pick.box.id, {}))
        self.query_one("#agent-info", Static).update(info(pick, load))
        rows = result_rows(pick)
        self.replies = [text for _, text in rows]
        panel = self.query_one("#result-list", OptionList)
        fill(panel, [row for row, _ in rows], "No results yet.", panel.highlighted)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id != "result-list" or event.option_index >= len(self.replies):
            return
        event.stop()
        self.app.push_screen(ResultScreen(task_of(self.target), self.replies[event.option_index]))

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        self.reload_tab()

    def reload_tab(self) -> None:
        """Artifacts and logs load when you look at them, so moving the cursor never wakes
        a sandbox."""
        active = self.query_one("#tabs", TabbedContent).active
        if not self.target:
            return
        loaders = {"artifacts": lambda: self.query_one(ArtifactsPane).load(),
                   "transcript": lambda: self.query_one("#transcript-view").load(self.target),
                   "logs": lambda: self.load_logs(self.target),
                   "agent-log": lambda: self.query_one("#agent-log-view").load(self.target)}
        if active in loaders:
            loaders[active]()

    def showing(self, box: str) -> bool:
        """Whether the details still show this sandbox's agent."""
        return bool(self.target) and self.target.box.id == box

    @work(thread=True, exclusive=True, group="logs")
    def load_logs(self, pick: Pick) -> None:
        """Boat's log for the sandbox: its own events, then the commands it ran. Boat keeps
        both while the sandbox is stopped, so this never resumes it."""
        box = pick.box.id
        try:
            lines = [Text("Sandbox events", "bold"), *map(Text, self.boat.sandbox_events(box)),
                     Text(""), Text("Commands Boat ran", "bold"),
                     Text(self.boat.commands(box) or "No commands yet.")]
        except Exception as error:  # noqa: BLE001 - shown, not raised
            lines = [Text(error_text(error), "red")]
        if self.showing(box):  # the cursor may have moved on
            self.app.call_from_thread(self.show_logs, lines)

    def show_logs(self, lines: list[Text]) -> None:
        self.log_text = "\n".join(line.plain for line in lines)
        log = self.query_one("#log-view", RichLog)
        log.clear()
        for line in lines:
            log.write(line)

    def copy_text(self) -> str:
        """The highlighted reply, the artifact in the viewer, or the logs."""
        active = self.query_one("#tabs", TabbedContent).active
        if active == "artifacts":
            return self.query_one(ArtifactsPane).shown
        if active == "logs":
            return self.log_text
        if active in ("transcript", "agent-log"):
            return self.query_one(f"#{active}-view", SessionView).text
        index = self.query_one("#result-list", OptionList).highlighted
        return self.replies[index] if index is not None and index < len(self.replies) else ""

    def action_tab(self, tab: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab

    def focus_results(self) -> None:
        self.action_tab("results")
        self.query_one("#result-list").focus()

    # The shell: one per agent, kept while the cursor is elsewhere

    def console(self) -> Console | None:
        return self.consoles.get(self.target.box.id) if self.target else None

    def attach(self, box_id: str, console: Console) -> None:
        self.consoles[box_id] = console
        self.query_one("#shell", TabPane).mount(console)
        console.display = bool(self.target) and self.target.box.id == box_id
        if console.display:
            self.query_one("#shell-hint").display = False
            self.show_shell()

    def show_shell(self) -> None:
        self.action_tab("shell")
        if console := self.console():
            self.call_after_refresh(console.focus)

    def on_console_left(self) -> None:
        self.focus_results()

    def on_console_closed(self, message: Console.Closed) -> None:
        self.consoles = {k: c for k, c in self.consoles.items() if c is not message.console}
        message.console.remove()
        self.query_one("#shell-hint").display = not self.console()
        self.notify("Console closed.")

    def forget(self, box_id: str) -> None:
        """The agent is closed: end its shell."""
        if console := self.consoles.pop(box_id, None):
            console.close()
            console.remove()

    def close_all(self) -> None:
        for console in self.consoles.values():
            console.close()
