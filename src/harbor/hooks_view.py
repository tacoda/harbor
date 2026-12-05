"""Webhooks and the OTel export, by hand.

Live events (`live_events = true`) manage Harbor's own `harbor-live` webhook and
point the export at Harbor's tunnel. This screen is for everything else: your
own endpoints, and the export when it goes to a vendor.
"""

from rich.text import Text
from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, OptionList

from harbor.boat import LIVE_WEBHOOK
from harbor.core import OtelExport, Webhook
from harbor.dashboard import fill
from harbor.dialogs import Ask, Confirm, ResultScreen


class Worker:
    """Run a Boat call off the UI thread, say how it went, and reload the screen."""

    def boat_call(self, done: str, fn, *args) -> None:
        self._boat_call(done, fn, *args)

    @work(thread=True, group="hooks")
    def _boat_call(self, done: str, fn, *args) -> None:
        ok, answer = self.app._call(fn, *args)
        if ok:
            message = done(answer) if callable(done) else done
            self.app.call_from_thread(self.notify, message)
            self.app.call_from_thread(self.action_load)


def hook_row(hook: Webhook) -> Text:
    """`webhook  ci  https://ci.example.com/boat  6 events`"""
    mine = "  (Harbor's live events)" if hook.name == LIVE_WEBHOOK else ""
    return Text.assemble(("webhook  ", "dim"), (hook.name, "bold"),
                         (f"  {hook.url}  {hook.events} events{mine}", "dim"))


def otel_row(export: OtelExport | None) -> Text:
    """`otel     https://otlp.example.com  ▲ 401 from collector`"""
    if not export:
        return Text.assemble(("otel     ", "dim"), ("not set · o sets it", "dim"))
    last = f"  last export {export.last_export:%H:%M}" if export.last_export else ""
    return Text.assemble(("otel     ", "dim"), export.endpoint, (last, "dim"),
                         (f"  ▲ {export.error}" if export.error else "", "red"))


def header_pair(text: str | None) -> dict[str, str]:
    """`dd-api-key=abc` becomes {"dd-api-key": "abc"}; blank means no header."""
    name, _, value = (text or "").partition("=")
    return {name.strip(): value.strip()} if name.strip() and value.strip() else {}


class HooksScreen(Worker, Screen):
    BINDINGS = [Binding("escape", "app.pop_screen", "Home"),
                Binding("n", "add", "New webhook"),
                Binding("r", "rotate", "Rotate secret"),
                Binding("o", "otel", "Set OTel"),
                Binding("x", "delete", "Delete"),
                Binding("g", "load", "Refresh")]

    def __init__(self):
        super().__init__()
        self.hooks: list[Webhook] = []
        self.export: OtelExport | None = None

    def compose(self) -> ComposeResult:
        yield Header()
        yield OptionList(id="hook-list")
        yield Footer()

    def on_mount(self) -> None:
        panel = self.query_one(OptionList)
        panel.border_title = "Webhooks and OTel · secrets show once, when made or rotated"
        panel.focus()
        self.action_load()

    @work(thread=True, group="hooks-list")
    def action_load(self) -> None:
        ok, hooks = self.app._call(self.app.boat.webhooks)
        ok_otel, export = self.app._call(self.app.boat.telemetry)
        if ok:
            self.app.call_from_thread(self.show, hooks, export if ok_otel else None)

    def show(self, hooks: list[Webhook], export: OtelExport | None) -> None:
        self.hooks, self.export = hooks, export
        panel = self.query_one(OptionList)
        rows = [hook_row(h) for h in hooks] + [otel_row(export)]
        fill(panel, rows, "", min(panel.highlighted or 0, len(rows) - 1))

    def highlighted(self) -> Webhook | None:
        """The webhook under the cursor, or None on the OTel row."""
        index = self.query_one(OptionList).highlighted
        return self.hooks[index] if index is not None and index < len(self.hooks) else None

    def ask(self, question: str, then, secret: bool = False) -> None:
        self.app.push_screen(Ask(question, secret=secret), lambda answer: answer and then(answer))

    def show_secret(self, name: str, secret: str) -> None:
        text = (f"`{secret}`\n\nBoat shows this signing secret once. Press C to copy it, "
                "and put it wherever your endpoint checks signatures.")
        self.app.push_screen(ResultScreen(f"Signing secret for {name}", text))

    @work(thread=True, group="hooks")
    def secret_call(self, name: str, fn, *args) -> None:
        ok, secret = self.app._call(fn, *args)
        if ok:
            self.app.call_from_thread(self.show_secret, name, secret)
            self.app.call_from_thread(self.action_load)

    def action_add(self) -> None:
        self.ask("Webhook name", lambda name: self.ask(
            "HTTPS URL on port 443 that gets every sandbox event",
            lambda url: self.secret_call(name, self.app.boat.add_webhook, name, url)))

    def action_rotate(self) -> None:
        if hook := self.highlighted():
            question = f"Rotate {hook.name}'s signing secret? Boat accepts the old one briefly."
            self.app.push_screen(Confirm(question, "Rotate"), lambda yes: yes and self.secret_call(
                hook.name, self.app.boat.rotate_webhook, hook.id))

    def action_otel(self) -> None:
        def header(endpoint: str) -> None:
            self.app.push_screen(
                Ask("One header for the vendor, like dd-api-key=... (hidden; blank for none)",
                    secret=True),
                lambda text: self.boat_call(lambda answer: answer, self.app.boat.set_telemetry,
                                            endpoint, header_pair(text)))
        self.ask("OTLP/HTTP endpoint (HTTPS, port 443 or 4318)", header)

    def action_delete(self) -> None:
        hook = self.highlighted()
        if hook:
            question = f"Delete webhook {hook.name}? Boat stops sending to {hook.url}."
            delete = (f"Deleted {hook.name}.", self.app.boat.delete_webhook, hook.id)
        elif self.export:
            question = f"Stop the OTel export to {self.export.endpoint}?"
            delete = ("OTel export removed.", self.app.boat.delete_telemetry)
        else:
            return
        self.app.push_screen(Confirm(question, "Delete"),
                             lambda yes: yes and self.boat_call(*delete))
