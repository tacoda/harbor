"""The agent form: repo, provider, model, and prompt for a new agent on a sandbox."""

from dataclasses import dataclass

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.screen import ModalScreen
from textual.widgets import Input, Label, Select

from harbor.core import Order, parse_repo


@dataclass(frozen=True)
class Choices:
    """What the form's lists offer."""

    providers: list[str]
    repos: list[str] | None  # owner/name from gh; empty while loading, None when gh failed
    snapshots: list[str] = ()  # ready snapshot names


def repo_options(repos: list[str]) -> list[tuple[str, str]]:
    return [("none", ""), *((f"{r.split('/')[1]} · {r.split('/')[0]}", r) for r in repos)]


class AgentForm(ModalScreen[Order | None]):
    """Enter in any field starts the agent. Tab moves on. Escape cancels."""

    BINDINGS = [Binding("escape", "dismiss", "Cancel")]

    def __init__(self, title: str, last: Order, choices: Choices):
        super().__init__()
        self.title_text = title
        self.last = last  # remembers the provider, model, and snapshot you chose before
        self.providers = choices.providers
        self.repos = choices.repos
        # Ready snapshots, plus the config's default even if Boat doesn't list it: a typo
        # shows up as Boat's error instead of an agent that quietly starts empty.
        self.snapshots = list(dict.fromkeys([*choices.snapshots, *filter(None, [last.snapshot])]))

    def compose(self) -> ComposeResult:
        with Vertical(id="agent-form"):
            yield Label(self.title_text, id="title")
            yield self._repo_field()
            known = self.last.provider in self.providers
            yield Select([(p, p) for p in self.providers], prompt="provider (required)",
                         value=self.last.provider if known else Select.NULL, id="provider")
            yield Input(self.last.model, placeholder="model (blank: harness default)", id="model")
            yield Input(placeholder="prompt: what should the agent do?", id="prompt")
            if self.snapshots:
                yield Select([(name, name) for name in self.snapshots],
                             prompt="saved snapshot (none: start empty)",
                             value=self.last.snapshot or Select.NULL, id="snapshot")
            yield Label("Enter starts the agent · Tab next field · Esc cancels", classes="hint")

    def _repo_field(self):
        """Your gh repos (type to jump), none first and chosen. Free text only if gh failed."""
        if self.repos is None:
            return Input(placeholder="repo: owner/name (optional)", id="repo")
        return Select(repo_options(self.repos), value="", allow_blank=False, id="repo")

    def set_repos(self, repos: list[str]) -> None:
        """gh answered after the form opened: fill the list, keeping what's chosen."""
        field = self.query_one("#repo")
        if isinstance(field, Select):
            chosen = field.value
            field.set_options(repo_options(repos))
            field.value = chosen if chosen in repos else ""

    def _repo(self) -> str:
        field = self.query_one("#repo")
        if isinstance(field, Select):
            return field.value or ""
        return parse_repo(field.value) if field.value.strip() else ""

    def on_mount(self) -> None:
        self.query_one("#repo").focus()

    def _text(self, field: str) -> str:
        return self.query_one(f"#{field}", Input).value.strip()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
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
        self.dismiss(Order(prompt=prompt, provider=provider, model=self._text("model"), repo=repo,
                           snapshot=self._choice("snapshot")))

    def _choice(self, field: str) -> str:
        """An optional list's value, or empty when it's unset or not shown."""
        fields = self.query(f"#{field}")
        value = fields.first(Select).value if fields else Select.NULL
        return "" if value is Select.NULL else value

