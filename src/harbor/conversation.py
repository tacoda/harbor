"""The conversation panel on the dashboard: the highlighted agent's conversation,
streaming in, with a message box under it.

Enter in the box sends a prompt, or steers when the agent is mid-turn. F8
interrupts the agent. Leaving the panel only stops Harbor from following; the
agent keeps working on Boat.
"""

import time

from textual import work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.widgets import Input, RichLog
from textual.worker import get_current_worker

from harbor.boat import Boat
from harbor.core import Line, Transcript, error_text
from harbor.view import Pick, render_line

RENDER_SECONDS = 0.15  # redraw at most this often while text streams in
HELP = "Enter sends, or steers while it works · F8 interrupt · esc back to the list"


class Conversation(Vertical):
    DEFAULT_CSS = """
    Conversation { border: round $accent; }
    Conversation RichLog { height: 1fr; padding: 0 1; }
    Conversation Input { height: 3; }
    """
    BINDINGS = [Binding("f8", "interrupt", "Interrupt agent")]

    def __init__(self, boat: Boat, **kwargs):
        super().__init__(**kwargs)
        self.boat = boat
        self.pick: Pick | None = None  # the app swaps in a fresh pick on every refresh
        self.border_subtitle = HELP

    def compose(self) -> ComposeResult:
        yield RichLog(wrap=True)
        yield Input(placeholder="message the agent")

    def show_agent(self, pick: Pick) -> None:
        """Follow this agent. Picking the same agent again keeps the stream going."""
        if self.pick and self.pick.key == pick.key:
            self.pick = pick
            return
        self.pick = pick
        self.border_title = f"{pick.agent.harness or 'agent'} · {pick.box.name}"
        self.query_one(RichLog).clear()
        self.follow(pick)

    def stop(self) -> None:
        """Stop following. The agent keeps working on Boat."""
        self.pick = None
        self.workers.cancel_group(self, "default")

    def focus_input(self) -> None:
        self.query_one(Input).focus()

    @work(thread=True, exclusive=True)
    def follow(self, pick: Pick) -> None:
        """Read the agent's stream until another agent is picked. Redraw at a steady pace."""
        worker, transcript = get_current_worker(), Transcript()
        stream = self.boat.stream(pick.box.id, pick.agent.id)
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
            self.app.call_from_thread(self.app.notify, error_text(error), severity="error")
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
        if not (text and self.pick):
            return
        box, agent = self.pick.box.id, self.pick.agent
        if agent.running:
            self.send("Steer sent", self.boat.steer, box, agent.id, text)
        else:
            self.send("Message sent", self.boat.prompt, box, agent, text)

    def action_interrupt(self) -> None:
        if self.pick:
            self.send("Interrupted", self.boat.interrupt, self.pick.box.id, self.pick.agent.id)

    @work(thread=True, group="send")
    def send(self, done: str, fn, *args) -> None:
        try:
            fn(*args)
            self.app.call_from_thread(self.app.notify, done)
        except Exception as error:  # noqa: BLE001 - every API failure goes to the user
            self.app.call_from_thread(self.app.notify, error_text(error), severity="error")
