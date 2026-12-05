"""Snapshots: every saved snapshot, and new agents started from one.

`S` in an agent's view saves its sandbox. This screen lists what is saved,
starts an agent from a ready one with Enter, and deletes one with x.
"""

from datetime import UTC, datetime

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, OptionList

from harbor.core import Snapshot
from harbor.dashboard import fill

LOOKS = {"ready": ("●", "green"), "saving": ("◌", "yellow"), "failed": ("▲", "red")}


def size_text(size: int | None) -> str:
    if size is None:
        return ""
    for unit in ("B", "KB", "MB"):
        if size < 1000:
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


def age_text(created: datetime | None, now: datetime) -> str:
    if created is None:
        return ""
    minutes = int((now - created).total_seconds() // 60)
    if minutes < 60:
        return f"{minutes}m ago" if minutes else "just now"
    hours = minutes // 60
    return f"{hours}h ago" if hours < 48 else f"{hours // 24}d ago"


def snapshot_row(snapshot: Snapshot, names: dict[str, str], now: datetime) -> Text:
    """`● ready  base  1.3 GB  from agent-tools  2h ago`"""
    mark, color = LOOKS.get(snapshot.status, ("?", "dim"))
    state = f"{mark} {snapshot.status}" + (f": {snapshot.error}" if snapshot.error else "")
    source = names.get(snapshot.source, snapshot.source)
    details = [size_text(snapshot.size_bytes), f"from {source}" if source else "",
               age_text(snapshot.created, now)]
    return Text.assemble((state, color), "  ", (snapshot.name, "bold"),
                         ("".join(f"  {d}" for d in details if d), "dim"))


class SnapshotsScreen(Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Home"),
                Binding("x", "delete", "Delete"),
                Binding("g", "load", "Refresh")]

    def __init__(self, names: dict[str, str]):
        super().__init__()
        self.names = names  # sandbox id -> name, to say where a snapshot came from
        self.items: list[Snapshot] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield OptionList(id="snapshot-list")
        yield Footer()

    def on_mount(self) -> None:
        panel = self.query_one(OptionList)
        panel.border_title = "Snapshots · Enter starts an agent from one"
        panel.focus()
        self.action_load()

    @work(thread=True, group="snapshots-screen")
    def action_load(self) -> None:
        ok, found = self.app._call(self.app.boat.snapshots)
        if ok:
            self.app.call_from_thread(self.show, found)

    def show(self, found: list[Snapshot]) -> None:
        self.items = sorted(found, key=lambda s: s.created.timestamp() if s.created else 0,
                            reverse=True)
        now = datetime.now(UTC)
        panel = self.query_one(OptionList)
        fill(panel, [snapshot_row(s, self.names, now) for s in self.items],
             "No snapshots. Press S in an agent's view to save its sandbox as one.",
             min(panel.highlighted or 0, max(len(self.items) - 1, 0)))

    def highlighted(self) -> Snapshot | None:
        index = self.query_one(OptionList).highlighted
        return self.items[index] if index is not None and index < len(self.items) else None

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        snapshot = self.highlighted()
        if snapshot and snapshot.status != "ready":
            self.notify(f"Snapshot {snapshot.name} is {snapshot.status}. Only a ready one "
                        "can start an agent.", severity="warning")
        elif snapshot:
            self.app.action_new_agent(snapshot.name)

    def action_delete(self) -> None:
        from harbor.app import Confirm  # the app imports this screen

        if snapshot := self.highlighted():
            question = f"Delete snapshot {snapshot.name}? New agents can't start from it after this."
            self.app.push_screen(Confirm(question, "Delete"),
                                 lambda yes: yes and self.delete(snapshot.name))

    @work(thread=True, group="snapshots-screen")
    def delete(self, name: str) -> None:
        ok, _ = self.app._call(self.app.boat.delete_snapshot, name)
        if ok:
            self.app.call_from_thread(self.notify, f"Deleted snapshot {name}.")
            self.app.call_from_thread(self.action_load)
            self.app.call_from_thread(self.app.load_snapshots)
