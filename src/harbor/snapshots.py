"""Snapshots: save a sandbox you've set up, then start new sandboxes from it.

The Snapshots dialog (S) lists saved snapshots. `s` saves the highlighted
sandbox under a name, `x` deletes the selected snapshot, and escape closes it.
The new-sandbox form (n) can start from any ready snapshot.
"""

import re

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Input, Label, OptionList, Select
from textual.widgets.option_list import Option

from harbor.core import Box, Snapshot

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")  # Boat's rule for snapshot names
STATUS_STYLE = {"ready": "green", "saving": "yellow", "failed": "red"}


def snapshot_label(snapshot: Snapshot) -> Text:
    size = f"  {snapshot.size_bytes / 1e9:.1f} GB" if snapshot.size_bytes else ""
    status = Text(f"{snapshot.status:<7}", STATUS_STYLE.get(snapshot.status, ""))
    note = f"  {snapshot.error}" if snapshot.error else size
    return status + Text(f" {snapshot.name}") + Text(note, "dim")


class SnapshotsScreen(ModalScreen[None]):
    BINDINGS = [Binding("escape", "dismiss", "Close"), Binding("s", "save", "Save sandbox"),
                Binding("x", "delete", "Delete")]

    class Save(Message):
        def __init__(self, box: Box, name: str):
            super().__init__()
            self.box, self.name = box, name

    class Delete(Message):
        def __init__(self, name: str):
            super().__init__()
            self.name = name

    def __init__(self, snapshots: list[Snapshot], box: Box | None):
        super().__init__()
        self.snapshots, self.box = snapshots, box

    def compose(self) -> ComposeResult:
        with Vertical(id="snapshots"):
            yield Label("Snapshots", id="title")
            yield OptionList(*[Option(snapshot_label(s)) for s in self.snapshots]
                             or [Option(Text("No snapshots yet.", "dim"), disabled=True)])
            source = f"save {self.box.name}" if self.box else "highlight a sandbox to save it"
            yield Label(f"s {source} · x delete · esc close", classes="hint")
            yield Input(placeholder="snapshot name", id="name")

    def on_mount(self) -> None:
        self.query_one("#name").display = False
        panel = self.query_one(OptionList)
        panel.highlighted = 0 if self.snapshots else None
        panel.focus()

    def action_save(self) -> None:
        if not self.box:
            self.notify("Close this, highlight a sandbox, then press S again.", severity="warning")
            return
        name = self.query_one("#name", Input)
        name.display, name.value, name.placeholder = True, "", f"name for {self.box.name}"
        name.focus()

    def action_delete(self) -> None:
        panel = self.query_one(OptionList)
        if panel.highlighted is None or not self.snapshots:
            return
        name = self.query_one("#name", Input)
        target = self.snapshots[panel.highlighted].name
        name.display, name.value = True, ""
        name.placeholder = f"type {target} to delete it for good"
        name.focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        typed, placeholder = event.value.strip(), event.input.placeholder
        if placeholder.startswith("type "):
            self._confirm_delete(typed, placeholder.split()[1])
        elif NAME.match(typed):
            self.post_message(self.Save(self.box, typed))
            self.dismiss()
        else:
            self.notify("Use lowercase letters, digits, and dashes.", severity="warning")

    def _confirm_delete(self, typed: str, target: str) -> None:
        if typed != target:
            self.notify("Delete canceled: the name did not match.", severity="warning")
            self.query_one("#name").display = False
            self.query_one(OptionList).focus()
            return
        self.post_message(self.Delete(target))
        self.dismiss()


class NewSandbox(ModalScreen[tuple[str, str] | None]):
    """A name, and optionally a ready snapshot to start from."""

    BINDINGS = [Binding("escape", "dismiss", "Cancel")]

    def __init__(self, snapshots: list[Snapshot]):
        super().__init__()
        self.ready = [s.name for s in snapshots if s.status == "ready"]

    def compose(self) -> ComposeResult:
        with Vertical(id="new-sandbox"):
            yield Label("New sandbox", id="title")
            yield Input(placeholder="name", id="name")
            if self.ready:
                yield Select([(name, name) for name in self.ready],
                             prompt="snapshot (none: an empty sandbox)", id="snapshot")
            yield Label("Enter creates it · Esc cancels", classes="hint")

    def on_mount(self) -> None:
        self.query_one("#name").focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        name = event.value.strip()
        if not name:
            self.notify("Name it first.", severity="warning")
            return
        found = self.query("#snapshot")
        value = found.first(Select).value if found else Select.NULL
        self.dismiss((name, "" if value is Select.NULL else value))
