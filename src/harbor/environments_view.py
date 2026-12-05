"""Environments: what Boat passes into a sandbox, by name only.

A snapshot holds the tools; an environment holds the keys. Harbor never shows a
variable's value or a secret file's contents, and it reads a secret file from a
local path, so the contents are never typed or shown either.
"""

from pathlib import Path

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, OptionList, Static

from harbor.core import Environment
from harbor.dashboard import fill
from harbor.dialogs import Ask, Confirm


def count(n: int, word: str, plural: str = "") -> str:
    return f"{n} {word if n == 1 else plural or word + 's'}" if n else ""


def passes_text(env: Environment) -> str:
    return f"passes {', '.join(env.passes)}" if env.passes else "passes nothing"


def environment_row(env: Environment) -> Text:
    """`○ tools  v3  passes github, secrets  1 variable  1 file`"""
    details = ["default" if env.default else "", f"v{env.version}",
               count(env.sandboxes, "sandbox", "sandboxes"),
               passes_text(env), count(len(env.variables), "variable"),
               count(len(env.files), "file")]
    return Text.assemble(("● " if env.default else "○ ", "green" if env.default else "dim"),
                         (env.name, "bold"), ("".join(f"  {d}" for d in details if d), "dim"))


class Worker:
    """What both environment screens share: run a Boat call off the UI thread."""

    def boat_call(self, done: str, fn, *args) -> None:
        self._boat_call(done, fn, *args)

    @work(thread=True, group="environments")
    def _boat_call(self, done: str, fn, *args) -> None:
        ok, answer = self.app._call(fn, *args)
        if ok:
            message = done(answer) if callable(done) else done
            self.app.call_from_thread(self.notify, message)
            self.app.call_from_thread(self.action_load)


class EnvironmentsScreen(Worker, Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Home"),
                Binding("n", "new", "New"),
                Binding("x", "delete", "Delete"),
                Binding("g", "load", "Refresh")]

    def __init__(self):
        super().__init__()
        self.items: list[Environment] = []

    def compose(self) -> ComposeResult:
        yield Header()
        yield OptionList(id="environment-list")
        yield Footer()

    def on_mount(self) -> None:
        panel = self.query_one(OptionList)
        panel.border_title = "Environments · Enter opens one · names only, never values"
        panel.focus()
        self.action_load()

    @work(thread=True, group="environments-list")
    def action_load(self) -> None:
        ok, found = self.app._call(self.app.boat.environments)
        if ok:
            self.app.call_from_thread(self.show, found)

    def show(self, found: list[Environment]) -> None:
        self.items = found
        panel = self.query_one(OptionList)
        fill(panel, [environment_row(e) for e in found], "No environments.",
             min(panel.highlighted or 0, max(len(found) - 1, 0)))

    def highlighted(self) -> Environment | None:
        index = self.query_one(OptionList).highlighted
        return self.items[index] if index is not None and index < len(self.items) else None

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        if env := self.highlighted():
            self.app.push_screen(EnvironmentScreen(env))

    def action_new(self) -> None:
        question = "New environment name. It starts safe: its sandboxes get nothing of yours."
        self.app.push_screen(Ask(question), lambda name: name and self.boat_call(
            f"Created environment {name}.", self.app.boat.create_environment, name))

    def action_delete(self) -> None:
        if env := self.highlighted():
            question = f"Delete environment {env.name}? Sandboxes can't join it after this."
            self.app.push_screen(Confirm(question, "Delete"), lambda yes: yes and self.boat_call(
                f"Deleted environment {env.name}.", self.app.boat.delete_environment, env.id))


class EnvironmentScreen(Worker, Screen):
    """One environment: its variables and secret files, by name."""

    BINDINGS = [Binding("escape", "app.pop_screen", "Back"),
                Binding("a", "set_variable", "Set variable"),
                Binding("f", "secret_file", "Secret file"),
                Binding("x", "remove", "Remove"),
                Binding("s", "safe", "Safe on/off"),
                Binding("u", "upgrade", "Upgrade sandboxes")]

    def __init__(self, env: Environment):
        super().__init__()
        self.env = env

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static(id="environment-info")
        yield OptionList(id="environment-items")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one(OptionList).focus()
        self.show(self.env)

    @work(thread=True, group="environment")
    def action_load(self) -> None:
        ok, found = self.app._call(self.app.boat.environments)
        env = next((e for e in found if e.id == self.env.id), None) if ok else None
        if env:
            self.app.call_from_thread(self.show, env)

    def show(self, env: Environment) -> None:
        self.env = env
        self.query_one("#environment-info", Static).update(environment_row(env))
        rows = [Text.assemble(("variable  ", "dim"), name) for name in env.variables]
        rows += [Text.assemble(("file      ", "dim"), path) for path in env.files]
        panel = self.query_one(OptionList)
        fill(panel, rows, "No variables or secret files. a sets one, f uploads one.",
             min(panel.highlighted or 0, max(len(rows) - 1, 0)))

    def ask(self, question: str, then, secret: bool = False) -> None:
        self.app.push_screen(Ask(question, secret=secret), lambda answer: answer and then(answer))

    def action_set_variable(self) -> None:
        env = self.env
        self.ask("Variable name", lambda key: self.ask(
            f"Value for {key} (hidden)", lambda value: self.boat_call(
                f"Set {key}. New version made.", self.app.boat.set_variable, env.id, key, value),
            secret=True))

    def action_secret_file(self) -> None:
        self.ask("Path in the sandbox, relative to the workspace (like .npmrc)",
                 lambda path: self.ask(f"Local file to upload as {path}",
                                       lambda local: self.upload(path, local)))

    def upload(self, path: str, local: str) -> None:
        try:
            contents = Path(local).expanduser().read_text()
        except OSError as error:
            self.notify(f"Can't read {local}: {error.strerror}", severity="error")
            return
        self.boat_call(f"Wrote {path}. New version made.", self.app.boat.set_secret_file,
                       self.env.id, path, contents)

    def action_remove(self) -> None:
        index = self.query_one(OptionList).highlighted
        names = [("variable", v) for v in self.env.variables]
        names += [("file", f) for f in self.env.files]
        if index is None or index >= len(names):
            return
        kind, name = names[index]
        remove = self.app.boat.delete_variable if kind == "variable" else (
            self.app.boat.delete_secret_file)
        self.app.push_screen(Confirm(f"Remove {kind} {name} from {self.env.name}?", "Remove"),
                             lambda yes: yes and self.boat_call(
                                 f"Removed {name}.", remove, self.env.id, name))

    def action_safe(self) -> None:
        safe = not self.env.passes
        question = (f"Let {self.env.name} pass your GitHub access, secrets, and credentials "
                    "into its sandboxes?" if safe else
                    f"Make {self.env.name} safe? Its sandboxes get nothing of yours.")
        self.app.push_screen(Confirm(question, "Yes"), lambda yes: yes and self.boat_call(
            "Safe setting changed.", self.app.boat.set_safe, self.env.id, not safe))

    def action_upgrade(self) -> None:
        self.boat_call(lambda moved: f"Moved {moved[0]} sandbox(es) to v{self.env.version}; "
                                     f"{moved[1]} failed.",
                       self.app.boat.upgrade_environment, self.env.id)
