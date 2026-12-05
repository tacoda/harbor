"""A sandbox's view: its details, its agents, and a shell. Keys act on the sandbox.

Enter on an agent opens that agent's view. The view is made once per sandbox
and kept, so its shell keeps running while you're elsewhere.
"""

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.message import Message
from textual.screen import Screen
from textual.widgets import Footer, Header, OptionList, Static, TabbedContent, TabPane

from harbor.console import Console
from harbor.core import Box
from harbor.dashboard import fill
from harbor.view import Pick, agent_label

SHELL_HINT = "Press c for a shell on this sandbox. ctrl+] leaves it; it keeps running."


def details(box: Box) -> Text:
    values = [f"{name} {value}" for name, value in box.details if value is not None
              and name not in ("sandbox", "state")]
    return Text.assemble((box.name, "bold"), "  ", (box.state, "cyan"), "   ",
                         (" · ".join(values), "dim"))


class SandboxScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Home"),
                Binding("r", "run('start_sandbox')", "Start"),
                Binding("s", "run('stop_sandbox')", "Stop"),
                Binding("a", "run('new_agent')", "New agent"),
                Binding("c", "run('shell')", "Shell"),
                Binding("f", "run('fork')", "Fork"),
                Binding("e", "run('rename')", "Rename"),
                Binding("x", "run('delete_sandbox')", "Delete"),
                Binding("o", "run('desktop')", "Desktop"),
                Binding("h", "run('toggle_hidden')", "Hidden agents"),
                Binding("1", "tab('agents')", "Agents", show=False),
                Binding("2", "tab('shell')", "Shell", show=False)]
    # Keys that only make sense in one state are hidden in the other.
    WHEN_STOPPED = {"start_sandbox"}
    WHEN_RUNNING = {"stop_sandbox", "shell", "desktop"}

    class AgentOpened(Message):
        def __init__(self, pick: Pick):
            super().__init__()
            self.pick = pick

    def __init__(self, box: Box, agents: list):
        super().__init__()
        self.box, self.agents = box, agents
        self.rows: list[Pick] = []

    @property
    def target(self) -> Pick:
        return Pick(self.box)

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="box-info")
        with TabbedContent(id="tabs"):
            with TabPane("Agents", id="agents"):
                yield OptionList(id="agent-list")
            with TabPane("Shell", id="shell"):
                yield Static(SHELL_HINT, id="shell-hint")
        yield Footer()

    def on_mount(self) -> None:
        self.update(self.box, self.agents, {})
        self.query_one("#agent-list").focus()

    def update(self, box: Box, agents: list, marks: dict) -> None:
        """Fresh data from the app's refresh. Keeps the highlighted agent."""
        self.box, self.agents = box, agents
        self.sub_title = box.name
        self.query_one("#box-info", Static).update(details(box))
        panel = self.query_one("#agent-list", OptionList)
        keep = self.rows[panel.highlighted].key if panel.highlighted is not None and self.rows else None
        self.rows = [Pick(box, agent) for agent in agents]
        rows = [agent_label(p.agent) + (Text(f"  {marks[p.key]}", "cyan") if p.key in marks
                                        else Text()) for p in self.rows]
        keys = [p.key for p in self.rows]
        fill(panel, rows, "No agents yet. Press a to start one.",
             keys.index(keep) if keep in keys else 0)
        self.refresh_bindings()  # Start and Stop follow the sandbox's state

    def action_run(self, action: str) -> None:
        getattr(self.app, f"action_{action}")()

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action != "run":
            return True
        name = parameters[0]
        if name in self.WHEN_STOPPED:
            return not self.box.live
        return self.box.live if name in self.WHEN_RUNNING else True

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if event.option_index < len(self.rows):
            self.post_message(self.AgentOpened(self.rows[event.option_index]))

    def copy_text(self) -> str:
        return self.box.id

    def action_tab(self, tab: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab

    def show_tab(self, tab: str) -> None:
        self.action_tab(tab)

    def console(self) -> Console | None:
        found = self.query(Console)
        return found.first() if found else None

    def attach(self, console: Console) -> None:
        self.query_one("#shell-hint").display = False
        self.query_one("#shell", TabPane).mount(console)
        self.show_shell()

    def show_shell(self) -> None:
        self.action_tab("shell")
        if console := self.console():
            self.call_after_refresh(console.focus)

    def on_console_left(self) -> None:
        self.action_tab("agents")
        self.query_one("#agent-list").focus()

    def on_console_closed(self, message: Console.Closed) -> None:
        message.console.remove()
        self.query_one("#shell-hint").display = True
        self.notify("Shell closed.")

    def close(self) -> None:
        if console := self.console():
            console.close()
