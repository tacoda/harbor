"""The dispatch form: repo, provider, model, and prompt on one screen."""

from dataclasses import dataclass, field

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Select

from harbor.core import Order, parse_repo


@dataclass(frozen=True)
class Choices:
    """What the form offers: the workspace's providers and gh repos."""

    providers: list[str]
    repos: list[str] = field(default_factory=list)
    new_sandbox: bool = False


class Dispatch(ModalScreen[Order | None]):
    """Enter in any field dispatches. Tab moves on. Escape cancels."""

    BINDINGS = [Binding("escape", "dismiss", "Cancel")]

    def __init__(self, title: str, last: Order, choices: Choices):
        super().__init__()
        self.providers = choices.providers
        self.repos = choices.repos
        self.new_sandbox = choices.new_sandbox
        self.title_text = title
        self.last = last

    def compose(self) -> ComposeResult:
        with Vertical(id="dispatch"):
            yield Label(self.title_text, id="title")
            yield self._repo_field()
            if self.new_sandbox:
                yield Input(placeholder="sandbox name (optional)", id="name")
            known = self.last.provider in self.providers
            yield Select([(p, p) for p in self.providers], prompt="provider (required)",
                         value=self.last.provider if known else Select.NULL, id="provider")
            yield Input(self.last.model, placeholder="model (blank: harness default)", id="model")
            yield Input(placeholder="prompt: what should the agent do?", id="prompt")
            yield Label("Enter dispatches · Tab next field · Esc cancels", classes="hint")

    def _repo_field(self):
        """A gh repo list when there is one (type to jump), else free text."""
        if not self.repos:
            return Input(placeholder="repo: owner/name (optional)", id="repo")
        options = [(f"{repo.split('/')[1]} · {repo.split('/')[0]}", repo) for repo in self.repos]
        return Select(options, prompt="repo (none)", id="repo")

    def _repo(self) -> str:
        field = self.query_one("#repo")
        if isinstance(field, Select):
            return "" if field.value is Select.NULL else field.value
        return parse_repo(field.value) if field.value.strip() else ""

    def on_mount(self) -> None:
        self.query_one("#repo").focus()

    def _text(self, field: str) -> str:
        found = self.query(f"#{field}")
        return found.first(Input).value.strip() if found else ""

    def on_input_submitted(self) -> None:
        prompt = self._text("prompt")
        if not prompt:
            self.notify("Write a prompt first.", severity="warning")
            self.query_one("#prompt").focus()
            return
        provider = self.query_one("#provider", Select).value
        if provider is Select.NULL:
            self.notify("Choose a provider.", severity="warning")
            self.query_one("#provider", Select).focus()
            return
        try:
            repo = self._repo()
        except ValueError as error:
            self.notify(str(error), severity="error")
            return
        self.dismiss(Order(prompt=prompt, provider=provider,
                           model=self._text("model"), repo=repo, name=self._text("name")))
