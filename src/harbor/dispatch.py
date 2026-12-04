"""The dispatch form: repo, provider, model, and prompt on one screen."""

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Select

from harbor.core import Order, parse_repo


class Dispatch(ModalScreen[Order | None]):
    """Enter in any field dispatches. Tab moves on. Escape cancels."""

    BINDINGS = [Binding("escape", "dismiss", "Cancel")]

    def __init__(self, title: str, last: Order, new_sandbox: bool, providers: list[str]):
        super().__init__()
        self.providers = providers
        self.title_text = title
        self.last = last
        self.new_sandbox = new_sandbox

    def compose(self) -> ComposeResult:
        with Vertical(id="dispatch"):
            yield Label(self.title_text, id="title")
            yield Input(placeholder="repo: owner/name (optional)", id="repo")
            if self.new_sandbox:
                yield Input(placeholder="sandbox name (optional)", id="name")
            known = self.last.provider in self.providers
            yield Select([(p, p) for p in self.providers], prompt="provider (required)",
                         value=self.last.provider if known else Select.NULL, id="provider")
            yield Input(self.last.model, placeholder="model (blank: harness default)", id="model")
            yield Input(placeholder="prompt: what should the agent do?", id="prompt")
            yield Label("Enter dispatches · Tab next field · Esc cancels", classes="hint")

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
        provider = self.query_one(Select).value
        if provider is Select.NULL:
            self.notify("Choose a provider.", severity="warning")
            self.query_one(Select).focus()
            return
        try:
            repo = parse_repo(self._text("repo")) if self._text("repo") else ""
        except ValueError as error:
            self.notify(str(error), severity="error")
            return
        self.dismiss(Order(prompt=prompt, provider=provider,
                           model=self._text("model"), repo=repo, name=self._text("name")))
