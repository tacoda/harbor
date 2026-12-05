import tempfile
from datetime import UTC, datetime
from inspect import iscoroutinefunction
from pathlib import Path

from textual.widgets import RichLog, Select, Static

from harbor.app import Harbor
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Agent, Artifact, Box, Line, Order, Result, SshTarget
from harbor.local import Hidden
from harbor.message_bar import MessageBar

BOX = "bx_23456789"
OFF = "bx_abcdefgh"
AGENT = "c0a8f6c2-0000-4000-8000-000000000001"
RUNNING = Agent(AGENT, "codex", None, running=True, preview="fix tests", prompts=1)
IDLE = Agent(AGENT, "codex", None, running=False, preview="fix tests", prompts=1)
BASH = ["bash", "--norc", "--noprofile", "-i"]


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
        return [Box(BOX, "web", "ready", live=True), Box(OFF, "old", "archived", live=False)]

    def agents(self, box_id):
        return [self.agent]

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

    def events(self, box_id, agent_id):
        return [Line("prompt", "fix tests"), Line("response", "done")]

    def commands(self, box_id):
        return "12:00:00  exit 0  git status"


async def run(steps, inspect=lambda app: None, boat=None, repos=None):
    boat = boat or FakeBoat()
    hidden = Hidden(Path(tempfile.mkdtemp()) / "hidden.json")
    app = Harbor(boat, Settings(), poll_seconds=999, hidden=hidden)
    app.load_repos = lambda: setattr(app, "repos", repos or [])  # no gh in tests
    async with app.run_test(size=(120, 36)) as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        for step in steps:
            if iscoroutinefunction(step):
                await step(app, pilot)
            elif callable(step):
                step(app)
            elif isinstance(step, tuple):
                await pilot.press(*step)
            else:
                await pilot.press(step)
            await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        return boat, inspect(app)


async def into_web(app, pilot):
    """Open the web sandbox's view from Home."""
    app.query_one("#sandboxes").highlighted = 0
    app.query_one("#sandboxes").focus()
    await pilot.press("enter")
    await pilot.pause()


async def into_agent(app, pilot):
    """From Home, open the web sandbox's agent."""
    await into_web(app, pilot)
    await pilot.press("enter")
    await pilot.pause()


def choose(field, value):
    def step(app):
        app.screen.query_one(f"#{field}", Select).value = value
    return step


def acted(boat):
    return boat.calls


def by_id(calls):
    return [tuple(a.id if isinstance(a, Agent) else a for a in call) for call in calls]


def screen_name(app):
    return type(app.screen).__name__


def rows(app, selector):
    panel = app.screen.query_one(selector)
    return [str(panel.get_option_at_index(i).prompt) for i in range(panel.option_count)]


# Home


async def test_home_shows_numbers_and_one_line_per_sandbox():
    _, (cards, lines) = await run([], boat=FakeBoat(IDLE), inspect=lambda app: (
        [str(app.query_one(f"#metric-{i}", Static).render()).split("\n")[0] for i in range(4)],
        rows(app, "#sandboxes")))
    assert cards == ["1 / 2", "0", "1", "n/a"]
    assert lines[0].startswith("■ web  ready   ? 1 asks  $ idle, still billing")
    assert lines[1].startswith("■ old  archived")


async def test_home_only_shows_so_sandbox_keys_do_nothing_there():
    boat, _ = await run(["s", "r", "x", "a", "c"])
    assert acted(boat) == []


async def test_new_sandbox_from_home_and_escape_cancels():
    boat, _ = await run(["n", tuple("api"), "enter", "n", tuple("x"), "escape"])
    assert acted(boat) == [("create", "api")]


async def test_a_long_badge_line_stays_on_one_line():
    class Broken(FakeBoat):
        def boxes(self):
            return [Box(BOX, "web", "error", live=False, issue="error: " + "boom " * 60)]
    _, (lines, width) = await run([], boat=Broken(), inspect=lambda app: (
        rows(app, "#sandboxes"), app.query_one("#sandboxes").content_region.width))
    assert lines[0].endswith("…") and len(lines[0]) <= width


# Sandbox view


async def test_enter_opens_the_sandbox_and_keys_act_on_it():
    boat, name = await run([into_web, "r", "s", "f"], inspect=screen_name)
    assert name == "SandboxScreen"
    assert acted(boat) == [("stop", BOX), ("fork", BOX)]  # r: it's running already


async def into_old(app, pilot):
    app.open_sandbox(OFF)
    await pilot.pause()


async def test_a_stopped_sandbox_starts_with_r_and_has_no_stop_or_shell():
    boat, _ = await run([into_old, "s", "c", "r"])
    assert acted(boat) == [("resume", OFF)]


async def test_each_screen_shows_only_its_own_keys():
    def footer(app):
        return sorted(key for key, b in app.active_bindings.items() if b.binding.show and b.enabled)
    _, home = await run([], inspect=footer)
    _, box = await run([into_web], inspect=footer)
    _, agent = await run([into_agent], inspect=footer)
    assert {"r", "s", "x", "a", "y"}.isdisjoint(home)
    assert {"s", "a", "c", "x"} <= set(box) and "r" not in box  # running: no Start
    assert {"s", "t", "x", "p"} <= set(agent) and not {"y", "d", "r"} & set(agent)


async def test_escape_goes_back_home():
    _, name = await run([into_web, "escape"], inspect=screen_name)
    assert name == "Screen"


async def test_delete_needs_the_exact_id_and_returns_home():
    boat, name = await run([into_web, "x", tuple("nope"), "enter", "x", tuple(BOX), "enter"],
                           inspect=screen_name)
    assert acted(boat) == [("delete", BOX)] and name == "Screen"


TO_PROMPT = ["tab", "tab", "tab"]  # repo -> provider -> model -> prompt


async def test_a_starts_an_agent_on_the_sandbox():
    boat, _ = await run([into_web, "a", choose("provider", "codex"), tuple("tacoda/harbor"),
                         "tab", "tab", tuple("gpt-5"), "tab", tuple("go"), "enter"])
    assert acted(boat) == [("start_agent", Order(prompt="go", provider="codex", model="gpt-5",
                                                 repo="tacoda/harbor", boat=BOX))]


async def test_the_agent_form_needs_a_provider_and_a_good_repo():
    boat, _ = await run([into_web, "a", *TO_PROMPT, tuple("hi"), "enter", "escape",
                         "a", choose("provider", "pi"), tuple("not a repo"), *TO_PROMPT,
                         tuple("go"), "enter"])
    assert acted(boat) == []


async def test_repo_comes_from_the_gh_list():
    boat, _ = await run([into_web, "a", choose("repo", "tacoda/kiln"), choose("provider", "pi"),
                         *TO_PROMPT, tuple("go"), "enter"], repos=["tacoda/harbor", "tacoda/kiln"])
    assert acted(boat)[0][1].repo == "tacoda/kiln"


def bash_for_ssh(monkeypatch):
    monkeypatch.setattr(Harbor, "_ssh_argv", lambda self, pick: BASH)


async def test_the_shell_tab_survives_going_home_and_back(monkeypatch):
    bash_for_ssh(monkeypatch)

    async def check(app, pilot):
        await pilot.pause(0.5)
        app.seen = [isinstance(app.focused, Console)]
        await pilot.press("ctrl+right_square_bracket", "escape")
        await pilot.pause()
        app.seen.append(screen_name(app))
        await into_web(app, pilot)
        await pilot.press("c")
        await pilot.pause()
        app.seen.append(isinstance(app.focused, Console))
    _, seen = await run([into_web, "c", check], inspect=lambda app: app.seen)
    assert seen == [True, "Screen", True]


async def test_the_shell_needs_a_running_sandbox():
    _, consoles = await run([into_old, "c"], inspect=lambda app: len(app.screen.query(Console)))
    assert consoles == 0


async def test_shell_authorizes_the_key_and_pins_the_host(monkeypatch):
    monkeypatch.setattr("harbor.app.public_key", lambda key: "ssh-ed25519 AAAA me")
    monkeypatch.setattr("harbor.app.pin", lambda target: True)
    monkeypatch.setattr("harbor.sandbox_view.SandboxScreen.attach",
                        lambda self, console: setattr(self.app, "argv", console.argv))
    boat = FakeBoat()
    boat.ssh = lambda box_id, key: (boat.calls.append(("ssh", box_id, key)) or
                                    SshTarget("1.2.3.4", 22, "user", "ssh-ed25519 HOST"))
    _, argv = await run([into_web, "c"], boat=boat, inspect=lambda app: app.argv)
    assert boat.calls == [("ssh", BOX, "ssh-ed25519 AAAA me")]
    assert argv[-1] == "user@1.2.3.4" and "StrictHostKeyChecking=yes" in argv


# Agent view


async def test_enter_on_an_agent_opens_its_view_and_escape_goes_back():
    _, names = await run([into_agent, lambda app: setattr(app, "seen", [screen_name(app)]),
                          "escape"], inspect=lambda app: app.seen + [screen_name(app)])
    assert names == ["AgentScreen", "SandboxScreen"]


async def test_agent_keys_act_on_the_agent():
    boat, _ = await run([into_agent, "t", tuple("this way"), "enter", "s"])
    assert acted(boat) == [("steer", BOX, AGENT, "this way"), ("interrupt", BOX, AGENT)]


async def test_y_d_p_answer_a_waiting_agent():
    boat, _ = await run([into_agent, "y", "d", tuple("too risky"), "enter", "d", "enter",
                         "p", tuple("use v2"), "enter"], boat=FakeBoat(IDLE))
    assert [call[3] for call in acted(boat)] == [
        "Approved. Go ahead.", "Denied. Don't do that. too risky", "Denied. Don't do that.",
        "use v2"]


async def test_y_and_d_wait_for_the_turn_to_end_and_r_continues_one():
    boat, _ = await run([into_agent, "y", "d", "r"])
    assert acted(boat) == []
    boat, _ = await run([into_agent, "r"], boat=FakeBoat(IDLE))
    assert by_id(acted(boat)) == [("prompt", BOX, AGENT, "Continue where you left off.")]


async def test_results_list_every_reply_and_enter_shows_one():
    async def open_first(app, pilot):
        app.screen.query_one("#result-list").highlighted = 0
        await pilot.press("enter")
        await pilot.pause()
    _, (lines, name) = await run(
        [into_agent, lambda app: setattr(app, "seen", rows(app, "#result-list")), open_first],
        inspect=lambda app: (app.seen, screen_name(app)))
    assert lines[0].startswith("12:05  codex  Should I also update the docs?")
    assert lines[1].startswith("12:00  codex  I read the repo.")
    assert name == "ResultScreen"


async def test_the_message_bar_sends_or_steers_and_f8_interrupts():
    async def say(app, pilot):
        app.screen.query_one(MessageBar).focus_input()
        await pilot.press(*"more", "enter", "f8")
    boat, _ = await run([into_agent, say])
    assert acted(boat) == [("steer", BOX, AGENT, "more"), ("interrupt", BOX, AGENT)]
    boat, _ = await run([into_agent, say], boat=FakeBoat(IDLE))
    assert by_id(acted(boat))[0] == ("prompt", BOX, AGENT, "more")


async def test_x_hides_the_agent_and_h_brings_it_back():
    async def agents_listed(app, pilot):
        app.seen = getattr(app, "seen", []) + [len(app.screen.rows)]
    boat, seen = await run([into_agent, "x", agents_listed, "h", agents_listed],
                           inspect=lambda app: app.seen)
    assert acted(boat) == [] and seen == [0, 1]


async def test_artifacts_tab_lists_and_views_each_kind():
    async def look(app, pilot):
        from harbor.artifacts_pane import ArtifactsPane
        await app.workers.wait_for_complete()
        await pilot.pause()
        pane = app.screen.query_one(ArtifactsPane)
        app.seen = [[(a.kind, a.title) for a in pane.items]]
        for index in (0, 1, 3):
            pane.query_one("OptionList").highlighted = index
            await app.workers.wait_for_complete()
            await pilot.pause()
            app.seen.append("\n".join(line.text for line in pane.query_one(RichLog).lines))
    _, (kinds, diff, file, conversation) = await run([into_agent, "v", look],
                                                     inspect=lambda app: app.seen)
    assert kinds == [("diff", "harbor"), ("file", "harbor/app.py"), ("image", "/tmp/home.png"),
                     ("conversation", "codex: fix tests"), ("commands", "commands Boat ran")]
    assert diff.startswith("### /home/user/harbor") and "print('hi')" in file
    assert conversation == "› fix tests\ndone"


async def test_enter_on_an_image_downloads_and_opens_it(monkeypatch):
    opened = []
    monkeypatch.setattr("harbor.artifacts_pane.webbrowser.open", opened.append)

    async def enter(app, pilot):
        from harbor.artifacts_pane import ArtifactsPane
        await app.workers.wait_for_complete()
        panel = app.screen.query_one(ArtifactsPane).query_one("OptionList")
        panel.focus()
        panel.highlighted = 2
        await pilot.press("enter")
        await app.workers.wait_for_complete()
    await run([into_agent, "v", enter])
    assert len(opened) == 1 and opened[0].endswith("/harbor/home.png")


# Search


async def find(app, pilot, query):
    await pilot.press("slash")
    await pilot.pause()
    await pilot.press(*query)
    await pilot.pause(0.3)
    await pilot.press("enter")
    await pilot.pause()


async def test_search_opens_a_sandbox_or_an_agent():
    async def sandbox(app, pilot):
        await find(app, pilot, "sandbox old")
        app.seen = [screen_name(app), app.screen.target.key]

    async def agent(app, pilot):
        await find(app, pilot, "agent codex")
        app.seen += [screen_name(app), app.screen.target.key]
    _, seen = await run([sandbox, agent], inspect=lambda app: app.seen)
    assert seen == ["SandboxScreen", (OFF, None), "AgentScreen", (BOX, AGENT)]


async def test_search_offers_shells_only_for_running_sandboxes():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "shell web" in texts and "shell old" not in texts


async def test_C_copies_what_the_screen_shows(monkeypatch):
    copied = []
    monkeypatch.setattr(Harbor, "copy_to_clipboard", lambda self, text: copied.append(text))
    monkeypatch.setattr("harbor.app.shutil.which", lambda name: None)

    async def open_reply(app, pilot):
        app.screen.query_one("#result-list").highlighted = 1
        await pilot.press("C", "enter")
        await pilot.pause()
    await run(["C", into_web, "C", "enter", open_reply, "C"])
    assert copied == [BOX, BOX, "I read the repo.", "I read the repo."]
