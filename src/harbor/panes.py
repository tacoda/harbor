"""The panes grid: shell panes and agent panes, tiled, each kept until it closes.

One pane fills the screen. More panes tile two to a row. F2 moves to the next
pane. A pane's key is the key of its pick: (box id, None) for a shell,
(box id, agent id) for an agent.
"""

from math import ceil

from textual.containers import Grid
from textual.widget import Widget

from harbor.agent_pane import AgentPane
from harbor.console import Console
from harbor.diff_pane import DiffPane


class Panes(Grid):
    DEFAULT_CSS = "Panes { height: 1fr; grid-gutter: 0 1; }"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.open: dict[tuple, Widget] = {}

    def add(self, key: tuple, pane: Widget) -> None:
        self.open[key] = pane
        self.mount(pane)
        self._layout()

    def drop(self, pane: Widget) -> None:
        self.open = {k: p for k, p in self.open.items() if p is not pane}
        pane.remove()
        self._layout()

    def show(self, key: tuple) -> None:
        pane = self.open[key]
        if isinstance(pane, AgentPane):
            self.call_after_refresh(pane.focus_input)  # a new pane mounts its input first
        elif isinstance(pane, DiffPane):
            self.call_after_refresh(pane.focus_log)
        else:
            pane.focus()

    def focused_key(self) -> tuple | None:
        return next((k for k, p in self.open.items() if p.has_focus_within), None)

    def next_key(self) -> tuple | None:
        """The pane after the focused one, wrapping around."""
        keys = list(self.open)
        if not keys:
            return None
        current = self.focused_key()
        index = keys.index(current) + 1 if current in keys else 0
        return keys[index % len(keys)]

    def close_all(self) -> None:
        for pane in self.open.values():
            if isinstance(pane, Console):
                pane.close()

    def _layout(self) -> None:
        columns = 1 if len(self.open) <= 1 else 2
        self.styles.grid_size_columns = columns
        self.styles.grid_size_rows = max(1, ceil(len(self.open) / columns))
