"""The artifacts pane: what agents made on a sandbox, in a list with a viewer.

Artifacts are repo diffs, changed files, recent images, each agent's
conversation, and the commands Boat ran. A terminal can't draw an image, so
Enter on one downloads it and opens it on this machine. F5 lists again.
"""

import tempfile
import webbrowser
from pathlib import Path

from rich.syntax import Syntax
from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.widgets import OptionList, RichLog
from textual.widgets.option_list import Option

from harbor.boat import Boat
from harbor.core import Agent, Artifact, Box, error_text
from harbor.view import render_line

STYLES = (("###", "bold magenta"), ("diff --git", "bold"), ("+++", "bold"), ("---", "bold"),
          ("@@", "cyan"), ("+", "green"), ("-", "red"))
KIND_STYLE = {"diff": "magenta", "file": "", "image": "yellow", "conversation": "cyan",
              "commands": "cyan"}
IMAGE_NOTE = "An image. Press Enter to open it on this machine."


def diff_line(line: str) -> Text:
    style = next((style for start, style in STYLES if line.startswith(start)), "")
    return Text(line, style=style)


def logs(agents: list[Agent]) -> list[Artifact]:
    """Each agent's conversation, then the commands Boat ran."""
    talks = [Artifact("conversation", f"{a.harness or 'agent'}: {a.preview}", a.id) for a in agents]
    return talks + [Artifact("commands", "commands Boat ran")]


def label(artifact: Artifact) -> Text:
    kind = Text(f"{artifact.kind:<12}", KIND_STYLE.get(artifact.kind, ""))
    title = Text(artifact.title)
    title.no_wrap, title.overflow = True, "ellipsis"
    return kind + title


class ArtifactsPane(Horizontal):
    DEFAULT_CSS = """
    ArtifactsPane { height: 1fr; }
    ArtifactsPane OptionList { width: 45; border-right: solid $panel-lighten-2; }
    ArtifactsPane RichLog { width: 1fr; padding: 0 1; }
    """
    BINDINGS = [Binding("f5", "refresh_list", "Refresh artifacts")]

    def __init__(self, box: Box, boat: Boat, agents: list[Agent], **kwargs):
        super().__init__(**kwargs)
        self.box, self.boat, self.agents = box, boat, agents
        self.items: list[Artifact] = []
        self.shown = ""  # the plain text of what the viewer shows, for copying
        self.border_subtitle = "Enter opens an image · F5 refresh"

    def compose(self) -> ComposeResult:
        yield OptionList()
        yield RichLog(wrap=False)

    def on_mount(self) -> None:
        self.action_refresh_list()

    def focus_list(self) -> None:
        self.query_one(OptionList).focus()

    @work(thread=True, exclusive=True, group="list")
    def action_refresh_list(self) -> None:
        try:
            found = self.boat.artifacts(self.box.id)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self.app.call_from_thread(self.app.notify, error_text(error), severity="error")
            found = []
        self.app.call_from_thread(self.show_list, found + logs(self.agents))

    def show_list(self, items: list[Artifact]) -> None:
        self.items = items
        panel = self.query_one(OptionList)
        panel.clear_options()
        panel.add_options([Option(label(item)) for item in items])
        panel.highlighted = 0

    def on_option_list_option_highlighted(self, event: OptionList.OptionHighlighted) -> None:
        event.stop()
        self.view(self.items[event.option_index])

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        item = self.items[event.option_index]
        if item.kind == "image":
            self.open_image(item)

    @work(thread=True, exclusive=True, group="view")
    def view(self, item: Artifact) -> None:
        try:
            self.shown, lines = self.render_artifact(item)
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self.shown, lines = "", [Text(f"Could not load it: {error}", "red")]
        self.app.call_from_thread(self.show, lines)

    def render_artifact(self, item: Artifact) -> tuple[str, list]:
        """The artifact's plain text (for copying) and what the viewer shows. In a worker."""
        loaders = {"diff": self._diff, "file": self._file, "conversation": self._conversation,
                   "commands": self._commands}
        return loaders.get(item.kind, self._image)(item)

    def _diff(self, item: Artifact) -> tuple[str, list]:
        text = self.boat.diff(self.box.id, item.ref)
        return text, [diff_line(line) for line in text.splitlines()]

    def _file(self, item: Artifact) -> tuple[str, list]:
        text = self.boat.read_text(self.box.id, item.ref)
        return text, [Syntax(text, Syntax.guess_lexer(item.ref, text), line_numbers=True)]

    def _conversation(self, item: Artifact) -> tuple[str, list]:
        lines = [render_line(line) for line in self.boat.events(self.box.id, item.ref)]
        return "\n".join(line.plain for line in lines), lines

    def _commands(self, item: Artifact) -> tuple[str, list]:
        text = self.boat.commands(self.box.id)
        return text, [Text(text or "No commands yet.")]

    def _image(self, item: Artifact) -> tuple[str, list]:
        return item.ref, [Text(IMAGE_NOTE, "yellow")]

    def show(self, lines: list) -> None:
        viewer = self.query_one(RichLog)
        viewer.clear()
        for line in lines:
            viewer.write(line)

    @work(thread=True, group="open")
    def open_image(self, item: Artifact) -> None:
        try:
            folder = Path(tempfile.gettempdir()) / "harbor"
            folder.mkdir(exist_ok=True)
            local = folder / Path(item.ref).name
            local.write_bytes(self.boat.download(self.box.id, item.ref))
            webbrowser.open(local.as_uri())
        except Exception as error:  # noqa: BLE001 - shown, not raised
            self.app.call_from_thread(self.app.notify, error_text(error), severity="error")
