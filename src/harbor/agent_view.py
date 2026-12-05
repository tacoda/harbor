"""An agent's view: its results and artifacts, with a message bar. Keys act on the agent.

Results lists every reply the agent wrote, newest first; Enter opens one whole.
Artifacts holds the sandbox's diffs, files, and images, the conversation, and
the commands Boat ran. Escape goes back to the sandbox.
"""

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, OptionList, Static, TabbedContent, TabPane

from harbor.artifacts_pane import ArtifactsPane
from harbor.boat import Boat
from harbor.dashboard import fill, result_rows
from harbor.message_bar import MessageBar, ResultScreen
from harbor.view import Pick, agent_label


class AgentScreen(Screen):
    BINDINGS = [Binding("escape", "back", "Back"),
                Binding("y", "run('approve')", "Approve"),
                Binding("d", "run('deny')", "Deny"),
                Binding("r", "run('continue_agent')", "Continue"),
                Binding("t", "run('steer')", "Steer"),
                Binding("s", "run('stop_agent')", "Stop agent"),
                Binding("p", "run('prompt')", "Feedback"),
                Binding("x", "run('hide_agent')", "Hide"),
                Binding("v", "tab('artifacts')", "Artifacts"),
                Binding("1", "tab('results')", "Results", show=False),
                Binding("2", "tab('artifacts')", "Artifacts", show=False)]
    # Keys that only make sense in one state are hidden in the other.
    WHEN_WORKING = {"steer", "stop_agent"}
    WHEN_WAITING = {"approve", "deny", "continue_agent"}

    def __init__(self, pick: Pick, boat: Boat):
        super().__init__()
        self.target, self.boat = pick, boat
        self.replies: list[str] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="agent-info")
        with TabbedContent(id="tabs"):
            with TabPane("Results", id="results"):
                yield OptionList(id="result-list")
            with TabPane("Artifacts", id="artifacts"):
                yield ArtifactsPane(self.target.box, self.boat, [self.target.agent])
        yield MessageBar(self.boat)
        yield Footer()

    def on_mount(self) -> None:
        self.update(self.target)
        self.query_one("#result-list").focus()

    def update(self, pick: Pick) -> None:
        """Fresh data from the app's refresh."""
        self.target = pick
        agent = pick.agent
        self.sub_title = f"{agent.harness or 'agent'} · {pick.box.name}"
        model = f"   model {agent.model}" if agent.model else ""
        self.query_one("#agent-info", Static).update(
            agent_label(agent) + Text(f"   on {pick.box.name}{model}", "dim"))
        self.query_one(MessageBar).set_target(pick)
        rows = result_rows(pick.box, [agent])
        self.replies = [text for _, _, text in rows]
        panel = self.query_one("#result-list", OptionList)
        fill(panel, [row for row, _, _ in rows], "No results yet.", panel.highlighted)
        self.refresh_bindings()  # its keys follow whether it is working

    def action_run(self, action: str) -> None:
        getattr(self.app, f"action_{action}")()

    def check_action(self, action: str, parameters: tuple) -> bool:
        if action != "run":
            return True
        name, working = parameters[0], self.target.agent.running
        if name in self.WHEN_WORKING:
            return working
        return not working if name in self.WHEN_WAITING else True

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        if event.option_list.id != "result-list" or event.option_index >= len(self.replies):
            return
        event.stop()
        title = f"{self.target.agent.harness or 'agent'} · {self.target.box.name}"
        self.app.push_screen(ResultScreen(title, self.replies[event.option_index]))

    def copy_text(self) -> str:
        """The highlighted reply, or the artifact in the viewer."""
        if self.query_one("#tabs", TabbedContent).active == "artifacts":
            return self.query_one(ArtifactsPane).shown
        index = self.query_one("#result-list", OptionList).highlighted
        return self.replies[index] if index is not None and index < len(self.replies) else ""

    def action_tab(self, tab: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab

    def show_tab(self, tab: str) -> None:
        self.action_tab(tab)

    def action_back(self) -> None:
        """From the message bar to the results; from the results to the sandbox."""
        if self.query_one(MessageBar).has_focus_within:
            self.query_one("#result-list").focus()
        else:
            self.app.pop_screen()
