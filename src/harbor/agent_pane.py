"""An agent pane: the conversation streams in, and the box under it talks back.

Enter sends a prompt, or steers when the agent is in the middle of a turn.
F8 (or `/stop`) interrupts the agent. F4 (or `/close`) disconnects: the pane
closes and Harbor stops following, but the agent keeps working on Boat.
"""

import time

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.message import Message
from textual.widgets import Input, RichLog
from textual.worker import get_current_worker

from harbor.boat import Boat
from harbor.core import Line, Transcript
from harbor.view import Pick, render_line

RENDER_SECONDS = 0.15  # redraw at most this often while text streams in
HELP = "Enter sends, or steers while it works · F8 interrupt · F4 disconnect · esc home"


class AgentPane(Vertical):
    DEFAULT_CSS = """
    AgentPane { border: round $accent; }
    AgentPane RichLog { height: 1fr; padding: 0 1; }
    AgentPane Input { height: 3; }
    """

    BINDINGS = [
        Binding("f8", "interrupt", "Interrupt agent"),
        Binding("f4", "disconnect", "Disconnect (agent keeps running)"),
    ]

    class Closed(Message):
        def __init__(self, pane: "AgentPane"):
            super().__init__()
            self.pane = pane

    def __init__(self, pick: Pick, boat: Boat, **kwargs):
        super().__init__(**kwargs)
        self.pick = pick  # the app swaps in a fresh pick on every refresh
        self.boat = boat
        harness = pick.agent.harness or "agent"
        self.border_title = f"{harness} · {pick.box.name}"
        self.border_subtitle = HELP

    def compose(self) -> ComposeResult:
        yield RichLog(wrap=True)
        yield Input(placeholder="message the agent")

    def on_mount(self) -> None:
        self.follow()

    def focus_input(self) -> None:
        self.query_one(Input).focus()

    @work(thread=True, exclusive=True)
    def follow(self) -> None:
        """Read the agent's stream until the pane closes. Redraw at a steady pace."""
        worker, transcript = get_current_worker(), Transcript()
        stream = self.boat.stream(self.pick.box.id, self.pick.agent.id)
        shown, dirty = 0.0, False
        try:
            for update in stream:
                if worker.is_cancelled:
                    return
                if update:
                    transcript.apply(update)
                    dirty = True
                if dirty and time.monotonic() - shown > RENDER_SECONDS:
                    self.app.call_from_thread(self.show, transcript.lines())
                    shown, dirty = time.monotonic(), False
            if dirty:
                self.app.call_from_thread(self.show, transcript.lines())
        except Exception as error:  # noqa: BLE001 - a broken stream is shown, not raised
            self.app.call_from_thread(self.app.notify, str(error)[:300], severity="error")
        finally:
            stream.close()

    def show(self, lines: list[Line]) -> None:
        log = self.query_one(RichLog)
        log.clear()
        for line in lines:
            log.write(render_line(line))

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        text, event.input.value = event.value.strip(), ""
        backend, box, agent = self.boat, self.pick.box.id, self.pick.agent
        if text == "/close":
            self.action_disconnect()
        elif text == "/stop":
            self.action_interrupt()
        elif text and agent.running:
            self.send("Steer sent", backend.steer, box, agent.id, text)
        elif text:
            self.send("Prompt sent", backend.prompt, box, agent, text)

    def action_interrupt(self) -> None:
        self.send("Interrupted", self.boat.interrupt, self.pick.box.id, self.pick.agent.id)

    def action_disconnect(self) -> None:
        """Close the pane. Only Harbor stops listening; the agent keeps working."""
        self.post_message(self.Closed(self))

    @work(thread=True)
    def send(self, done: str, fn, *args) -> None:
        try:
            fn(*args)
            self.app.call_from_thread(self.app.notify, done)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.app.call_from_thread(self.app.notify, str(error)[:300], severity="error")
