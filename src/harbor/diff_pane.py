"""A diff pane: what the agents changed on a sandbox, as git shows it.

F5 runs the diff again. F4 closes the pane.
"""

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import RichLog

from harbor.boat import Boat
from harbor.core import Box

EMPTY = "No changes in any git repo under ~ on this sandbox."
STYLES = (("###", "bold magenta"), ("diff --git", "bold"), ("+++", "bold"), ("---", "bold"),
          ("@@", "cyan"), ("+", "green"), ("-", "red"))


def diff_line(line: str) -> Text:
    style = next((style for start, style in STYLES if line.startswith(start)), "")
    return Text(line, style=style)


class DiffPane(Vertical):
    DEFAULT_CSS = """
    DiffPane { border: round $accent; }
    DiffPane RichLog { height: 1fr; padding: 0 1; }
    """
    BINDINGS = [Binding("f5", "refresh_diff", "Refresh diff"), Binding("f4", "close", "Close")]

    class Closed(Message):
        def __init__(self, pane: "DiffPane"):
            super().__init__()
            self.pane = pane

    def __init__(self, box: Box, boat: Boat, **kwargs):
        super().__init__(**kwargs)
        self.box = box
        self.boat = boat
        self.border_title = f"diff · {box.name}"
        self.border_subtitle = "F5 refresh · F4 close · esc home"

    def compose(self) -> ComposeResult:
        yield RichLog(wrap=False)

    def on_mount(self) -> None:
        self.action_refresh_diff()

    def focus_log(self) -> None:
        self.query_one(RichLog).focus()

    def action_close(self) -> None:
        self.post_message(self.Closed(self))

    @work(thread=True, exclusive=True)
    def action_refresh_diff(self) -> None:
        self.app.call_from_thread(self.show, "Running git on the sandbox…")
        try:
            self.app.call_from_thread(self.show, self.boat.diff(self.box.id) or EMPTY)
        except Exception as error:  # noqa: BLE001 - a failed diff is shown, not raised
            self.app.call_from_thread(self.show, f"Diff failed: {error}")

    def show(self, text: str) -> None:
        log = self.query_one(RichLog)
        log.clear()
        for line in text.splitlines():
            log.write(diff_line(line))
