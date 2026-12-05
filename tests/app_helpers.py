"""What the app tests share: a fake Boat, a runner, and small steps."""

from datetime import UTC, datetime
from inspect import iscoroutinefunction

from textual.widgets import Select

from harbor.app import Harbor
from harbor.config import Settings
from harbor.core import (
    Agent,
    Artifact,
    Box,
    Environment,
    Line,
    OtelExport,
    Result,
    Snapshot,
    Webhook,
)

BOX = "bx_23456789"
OFF = "bx_abcdefgh"
AGENT = "c0a8f6c2-0000-4000-8000-000000000001"
RUNNING = Agent(AGENT, "codex", None, running=True, preview="fix tests", prompts=1)
IDLE = Agent(AGENT, "codex", None, running=False, preview="fix tests", prompts=1)
BASH = ["bash", "--norc", "--noprofile", "-i"]
LABELS = {"harbor/agent": AGENT, "harbor/harness": "codex", "harbor/task": "fix tests",
          "harbor/repo": "tacoda/harbor"}


class FakeBoat:
    """Same methods as harbor.boat.Boat. Records every call that changes something."""

    providers = ["claude", "codex", "kimi", "pi"]

    def __init__(self, agent=RUNNING):
        self.calls = []
        self.agent = agent

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
        return record

    def boxes(self):
        return [Box(BOX, "agent-fix-tests", "ready", live=True, labels=LABELS),
                Box(OFF, "agent-docs", "archived", live=False,
                    labels={**LABELS, "harbor/agent": "c2", "harbor/task": "write docs"})]

    def agent_of(self, box):
        if box.live:
            return self.agent
        return Agent(box.labels["harbor/agent"], "codex", None, running=False,
                     preview=box.labels["harbor/task"])

    def results(self, box_id, agent_id):
        return [Result("Should I also update the docs?", datetime(2026, 12, 4, 12, 5, tzinfo=UTC)),
                Result("I read the repo.", datetime(2026, 12, 4, 12, 0, tzinfo=UTC))]

    def diff(self, box_id, repo=None):
        return "### /home/user/harbor (against origin/main)\n+added line\n-removed line"

    def artifacts(self, box_id):
        return [Artifact("diff", "harbor", "/home/user/harbor"),
                Artifact("file", "harbor/app.py", "/home/user/harbor/app.py"),
                Artifact("image", "/tmp/home.png", "/tmp/home.png")]

    def read_text(self, box_id, path):
        return "print('hi')"

    def download(self, box_id, path):
        return b"PNG"

    def events(self, box_id, agent_id, outputs=False):
        output = [("e5", Line("tool", "⚙ Bash · ls\n  │ README.md"))] if outputs else []
        return [("e1", Line("prompt", "fix tests")), ("e2", Line("response", "done")), *output]

    def follow(self, box_id, agent_id, outputs=False):
        """The live stream: text as it's written, a tool call, then its output arriving."""
        yield "msg:m1", Line("response", "Look"), ()
        yield "msg:m1", Line("response", "Looking at it"), ()
        yield "e3", Line("response", "Looking at it"), ("msg:m1",)
        yield "e4", Line("tool", "⚙ Bash · ls"), ()
        output = "\n  │ README.md" if outputs else ""
        yield "e4", Line("tool", f"⚙ Bash · ls{output}"), ()

    def sandbox_events(self, box_id):
        return ["12:00:00  sandbox.ready"]

    def commands(self, box_id):
        return "12:00:00  exit 0  git status"

    def snapshots(self):
        return [Snapshot("base", "ready", BOX), Snapshot("tools", "ready", BOX),
                Snapshot("half", "saving", BOX)]

    def environments(self):
        return [Environment("e1", "base", default=True, version=1, sandboxes=2),
                Environment("e2", "tools", version=3, passes=("github", "secrets"),
                            variables=("OPENAI_API_KEY",), files=(".npmrc",))]

    def upgrade_environment(self, environment_id):
        self.calls.append(("upgrade_environment", environment_id))
        return 2, 0

    def webhooks(self):
        return [Webhook("wh_1", "ci", "https://ci.example.com/boat", 6),
                Webhook("wh_2", "harbor-live", "https://x.trycloudflare.com/webhook", 6)]

    def telemetry(self):
        return OtelExport("https://otlp.example.com", None, "401 from collector")

    def add_webhook(self, name, url):
        self.calls.append(("add_webhook", name, url))
        return "whsec_new"

    def rotate_webhook(self, webhook_id):
        self.calls.append(("rotate_webhook", webhook_id))
        return "whsec_rotated"

    def set_telemetry(self, endpoint, headers):
        self.calls.append(("set_telemetry", endpoint, headers))
        return "Test export went through."

    def evidence(self, sandbox_id, folder, command, stamp):
        self.calls.append(("evidence", sandbox_id, folder, command))
        return f"~/harbor-evidence/{stamp}"

    def serve(self, sandbox_id, folder, command, port):
        self.calls.append(("serve", sandbox_id, folder, command, port))
        return f"https://{sandbox_id}-{port}.on.boat.dev/?_token=t"

    def wait_snapshot(self, name):
        self.calls.append(("wait_snapshot", name))
        return Snapshot(name, "ready", BOX)


def make_app(boat, repos=None, settings=None):
    app = Harbor(boat, settings or Settings(auto_stop_minutes=30), poll_seconds=999)
    app.load_repos = lambda: setattr(app, "repos", repos or [])  # no gh in tests
    return app


async def press(step, app, pilot):
    """A step is a coroutine, a plain function of the app, a tuple of keys, or one key."""
    if iscoroutinefunction(step):
        await step(app, pilot)
    elif callable(step):
        step(app)
    else:
        await pilot.press(*(step if isinstance(step, tuple) else (step,)))


async def run(steps, inspect=lambda app: None, boat=None, **options):
    boat = boat or FakeBoat()
    app = make_app(boat, **options)
    async with app.run_test(size=(120, 36)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        for step in steps:
            await press(step, app, pilot)
            await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        return boat, inspect(app)


def open_row(index):
    """Open the agent on this Home row: 0 is running, 1 is stopped."""
    async def step(app, pilot):
        app.query_one("#agents").highlighted = index
        app.query_one("#agents").focus()
        await pilot.press("enter")
        await pilot.pause()
    return step


into_agent, into_sleeper = open_row(0), open_row(1)


def choose(field, value):
    def step(app):
        app.screen.query_one(f"#{field}", Select).value = value
    return step


def acted(boat):
    """What changed on Boat, leaving out the wakes that come before it."""
    return [call for call in boat.calls if call[0] != "wake"]


def screen_name(app):
    return type(app.screen).__name__


def rows(app, selector):
    panel = app.screen.query_one(selector)
    return [str(panel.get_option_at_index(i).prompt) for i in range(panel.option_count)]


def footer(app):
    return {key for key, b in app.active_bindings.items() if b.binding.show and b.enabled}


# The agent view


def focused(app):
    return app.focused.id if app.focused else None


def open_tools(app):
    """Highlight the tools environment, so Enter opens it."""
    app.screen.query_one("#environment-list").highlighted = 1


def into_inbox(app):
    app.query_one("#inbox").focus()


def bash_for_ssh(monkeypatch):
    monkeypatch.setattr(Harbor, "_ssh_argv", lambda self, pick: BASH)


def desktop_boat(monkeypatch, url="https://desk.example/abc"):
    opened = []
    monkeypatch.setattr("harbor.app.webbrowser.open", opened.append)
    boat = FakeBoat()
    boat.desktop_url = lambda box_id: boat.calls.append(("desktop", box_id)) or url
    return boat, opened


# Search


async def find(app, pilot, query):
    await pilot.press("slash")
    await pilot.pause()
    await pilot.press(*query)
    await pilot.pause(0.3)
    await pilot.press("enter")
    await pilot.pause()


def find_step(query):
    async def step(app, pilot):
        await find(app, pilot, query)
        await app.workers.wait_for_complete()
    return step
