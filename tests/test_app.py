import tempfile
from inspect import iscoroutinefunction
from pathlib import Path

from textual.widgets import Input, RichLog, Select, Static

from harbor.agent_pane import AgentPane
from harbor.app import Harbor
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Agent, Box, Line, Order, SshTarget, Update
from harbor.dashboard import Dashboard
from harbor.local import Hidden
from harbor.panes import Panes

BOX = "bx_23456789"
OFF = "bx_abcdefgh"
AGENT = "c0a8f6c2-0000-4000-8000-000000000001"
RUNNING = Agent(AGENT, "codex", None, running=True, preview="fix tests", prompts=1)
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

    def last_reply(self, box_id, agent_id):
        return "Should I also update the docs?"

    def diff(self, box_id):
        return "### /home/user/harbor (against origin/main)\n+added line\n-removed line"

    def stream(self, box_id, agent_id):
        yield Update("ev:1", Line("prompt", "fix tests"))
        yield Update("msg:1", Line("response", "do"), append=True)
        yield Update("msg:1", Line("response", "ne"), append=True)


async def run(steps, inspect=lambda app: None, boat=None, repos=None):
    boat = boat or FakeBoat()
    hidden = Hidden(Path(tempfile.mkdtemp()) / "hidden.json")
    app = Harbor(boat, Settings(), poll_seconds=999, hidden=hidden)
    app.load_repos = lambda: setattr(app, "repos", repos or [])  # no gh in tests
    async with app.run_test() as pilot:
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


def row(index):
    """Highlight a row in the sandbox list: 0 web, 1 its agent, 2 old."""
    async def step(app, pilot):
        app.query_one("#sandboxes").focus()
        app.query_one("#sandboxes").highlighted = index
        await pilot.pause()
    return step


def choose(field, value):
    """Set a Select in the open form."""
    def step(app):
        app.screen.query_one(f"#{field}", Select).value = value
    return step


def acted(boat):
    return boat.calls


def by_id(calls):
    """Calls with any Agent argument replaced by its id."""
    return [tuple(a.id if isinstance(a, Agent) else a for a in call) for call in calls]


def cards(app):
    return [str(app.query_one(f"#metric-{i}", Static).render()).split("\n")[0] for i in range(4)]


def log_text(app):
    return "\n".join(line.text for line in app.query_one(AgentPane).query_one(RichLog).lines)


async def test_home_is_the_dashboard_with_every_sandbox():
    _, (numbers, keys) = await run([], inspect=lambda app: (
        cards(app), [p.key for p in app.query_one(Dashboard).rows["sandboxes"]]))
    assert numbers == ["1 / 2", "1", "0", "n/a"]
    assert keys == [(BOX, None), (BOX, AGENT), (OFF, None)]


async def test_keys_act_on_the_highlighted_row():
    boat, target = await run([row(0), "s", row(2), "r", "f"], inspect=lambda app: app.target.key)
    assert acted(boat) == [("stop", BOX), ("resume", OFF), ("fork", OFF)]
    assert target == (OFF, None)


async def test_box_keys_need_a_highlighted_row():
    boat, _ = await run(["s", "a"])
    assert acted(boat) == []


async def test_new_sandbox_asks_for_a_name_and_escape_cancels():
    boat, _ = await run(["n", tuple("api"), "enter", "n", tuple("x"), "escape"])
    assert acted(boat) == [("create", "api")]


async def test_delete_needs_the_exact_id():
    boat, _ = await run([row(0), "x", tuple("nope"), "enter", "x", tuple(BOX), "enter"])
    assert acted(boat) == [("delete", BOX)]


TO_PROMPT = ["tab", "tab", "tab"]  # repo -> provider -> model -> prompt


async def test_agent_form_runs_a_task_on_the_highlighted_sandbox():
    boat, _ = await run([row(0), "a", choose("provider", "codex"), tuple("tacoda/harbor"),
                         "tab", "tab", tuple("gpt-5"), "tab", tuple("go"), "enter"])
    assert acted(boat) == [("start_agent", Order(prompt="go", provider="codex", model="gpt-5",
                                              repo="tacoda/harbor", boat=BOX))]


async def test_agent_form_needs_a_provider():
    boat, _ = await run([row(0), "a", *TO_PROMPT, tuple("hi"), "enter"])
    assert acted(boat) == []


async def test_repo_comes_from_the_gh_list():
    boat, _ = await run([row(0), "a", choose("repo", "tacoda/kiln"), choose("provider", "pi"),
                         *TO_PROMPT, tuple("go"), "enter"], repos=["tacoda/harbor", "tacoda/kiln"])
    assert acted(boat)[0][1].repo == "tacoda/kiln"


async def test_agent_form_rejects_a_bad_repo():
    boat, _ = await run([row(0), "a", choose("provider", "pi"), tuple("not a repo"), *TO_PROMPT,
                         tuple("go"), "enter"])
    assert acted(boat) == []


async def test_agent_keys_act_on_the_highlighted_agent():
    boat, _ = await run([row(0), "i", row(1), "i", "p", tuple("go"), "enter",
                         "t", tuple("stop"), "enter"])
    assert acted(boat) == [("interrupt", BOX, AGENT), ("prompt", BOX, RUNNING, "go"),
                           ("steer", BOX, AGENT, "stop")]


async def test_enter_on_an_agent_opens_a_streaming_pane():
    _, (shown, text) = await run([row(1), "enter"], inspect=lambda app: (
        app.query_one(Panes).display, log_text(app)))
    assert shown and text == "› fix tests\ndone"


async def test_agent_pane_steers_a_running_agent_and_prompts_an_idle_one():
    async def say(app, pilot):
        await pilot.press(*"more", "enter")
    boat, _ = await run([row(1), "enter", say])
    assert acted(boat) == [("steer", BOX, AGENT, "more")]
    idle = Agent(AGENT, "codex", None, running=False)
    boat, _ = await run([row(1), "enter", say], boat=FakeBoat(idle))
    assert by_id(acted(boat)) == [("prompt", BOX, AGENT, "more")]


async def test_agent_pane_stop_and_close():
    async def say(app, pilot):
        await pilot.press(*"/stop", "enter")
        await pilot.pause()
        await pilot.press(*"/close", "enter")
    boat, (shown, open_panes) = await run([row(1), "enter", say], inspect=lambda app: (
        app.query_one(Panes).display, dict(app.query_one(Panes).open)))
    assert acted(boat) == [("interrupt", BOX, AGENT)]
    assert not shown and open_panes == {}


def bash_for_ssh(monkeypatch):
    monkeypatch.setattr(Harbor, "_ssh_argv", lambda self, pick: BASH)


async def test_enter_on_a_sandbox_opens_a_shell_that_survives_going_home(monkeypatch):
    bash_for_ssh(monkeypatch)

    async def check(app, pilot):
        await pilot.pause(0.5)
        app.seen = [app.query_one(Panes).display, isinstance(app.focused, Console)]
        await pilot.press("ctrl+right_square_bracket")
        await pilot.pause()
        app.seen += [app.query_one(Panes).display, list(app.query_one(Panes).open)]
        await pilot.press("w")
        await pilot.pause()
        app.seen.append(isinstance(app.focused, Console))
    _, seen = await run([row(0), "enter", check], inspect=lambda app: app.seen)
    assert seen == [True, True, False, [(BOX, None)], True]


async def test_f2_moves_between_panes(monkeypatch):
    bash_for_ssh(monkeypatch)

    async def cycle(app, pilot):
        await pilot.pause(0.5)
        app.seen = [type(app.focused).__name__]
        await pilot.press("f2")
        await pilot.pause()
        app.seen.append(type(app.focused).__name__)
    _, seen = await run([row(1), "enter", "escape", row(0), "enter", cycle],
                        inspect=lambda app: app.seen)
    assert seen == ["Console", "Input"]


async def test_shell_authorizes_the_key_and_pins_the_host(monkeypatch):
    monkeypatch.setattr("harbor.app.public_key", lambda key: "ssh-ed25519 AAAA me")
    monkeypatch.setattr("harbor.app.pin", lambda target: True)
    attached = []
    monkeypatch.setattr(Harbor, "_attach_shell", lambda self, pick, argv: attached.append(argv))
    boat = FakeBoat()
    boat.ssh = lambda box_id, key: (boat.calls.append(("ssh", box_id, key)) or
                                    SshTarget("1.2.3.4", 22, "user", "ssh-ed25519 HOST"))
    await run([row(0), "c"], boat=boat)
    assert boat.calls == [("ssh", BOX, "ssh-ed25519 AAAA me")]
    assert attached[0][-1] == "user@1.2.3.4" and "StrictHostKeyChecking=yes" in attached[0]


async def test_shell_needs_a_running_sandbox():
    boat, _ = await run([row(2), "c"])
    assert acted(boat) == []


async def find(app, pilot, query):
    await pilot.press("slash")
    await pilot.pause()
    await pilot.press(*query)
    await pilot.pause(0.3)
    await pilot.press("enter")
    await pilot.pause()


async def test_search_highlights_a_sandbox():
    async def step(app, pilot):
        await find(app, pilot, "sandbox old")
    _, target = await run([step], inspect=lambda app: app.target.key)
    assert target == (OFF, None)


async def test_search_opens_an_agent_pane():
    async def step(app, pilot):
        await find(app, pilot, "agent codex")
    _, (shown, focused) = await run([step], inspect=lambda app: (
        app.query_one(Panes).display, isinstance(app.focused, Input)))
    assert shown and focused


async def test_search_offers_shells_only_for_running_sandboxes():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "shell web" in texts and "shell old" not in texts


async def test_f8_interrupts_and_f4_disconnects_without_stopping_the_agent():
    boat, (shown, open_panes) = await run([row(1), "enter", "f8", "f4"], inspect=lambda app: (
        app.query_one(Panes).display, dict(app.query_one(Panes).open)))
    assert acted(boat) == [("interrupt", BOX, AGENT)]  # f4 sent nothing to Boat
    assert not shown and open_panes == {}


async def test_s_stops_the_agent_on_an_agent_row_and_the_sandbox_on_a_sandbox_row():
    boat, _ = await run([row(1), "s", row(0), "s"])
    assert acted(boat) == [("interrupt", BOX, AGENT), ("stop", BOX)]


async def test_r_continues_a_stopped_agent_and_starts_a_sandbox():
    idle = Agent(AGENT, "codex", None, running=False)
    boat, _ = await run([row(1), "r", row(2), "r"], boat=FakeBoat(idle))
    assert by_id(acted(boat)) == [("prompt", BOX, AGENT, "Continue where you left off."),
                                  ("resume", OFF)]


async def test_r_leaves_a_working_agent_alone():
    boat, _ = await run([row(1), "r"])
    assert acted(boat) == []


async def test_x_removes_an_agent_from_harbor_and_h_brings_it_back():
    def rows(app):
        return [p.key for p in app.query_one(Dashboard).rows["sandboxes"]]

    def seen(app):
        app.seen = getattr(app, "seen", []) + [rows(app)]
    boat, history = await run([row(1), "x", seen, "h", seen, row(1), "x", "h", seen],
                              inspect=lambda app: app.seen)
    assert acted(boat) == []  # nothing on Boat changed
    assert history == [[(BOX, None), (OFF, None)],
                       [(BOX, None), (BOX, AGENT), (OFF, None)],
                       [(BOX, None), (BOX, AGENT), (OFF, None)]]


IDLE = Agent(AGENT, "codex", None, running=False, preview="fix tests", prompts=1)


async def test_a_waiting_agent_shows_what_it_asked():
    _, rows = await run([], boat=FakeBoat(IDLE), inspect=lambda app: [
        str(app.query_one("#attention").get_option_at_index(i).prompt)
        for i in range(app.query_one("#attention").option_count)])
    assert rows[0].startswith("? codex · web  asks: Should I also update the docs?")


async def test_y_approves_d_denies_with_a_reason_and_p_gives_feedback():
    boat, _ = await run([row(1), "y", "d", tuple("too risky"), "enter", "d", "enter",
                         "p", tuple("use v2"), "enter"], boat=FakeBoat(IDLE))
    sent = [call[3] for call in acted(boat)]
    assert sent == ["Approved. Go ahead.", "Denied. Don't do that. too risky",
                    "Denied. Don't do that.", "use v2"]


async def test_approve_and_deny_wait_for_the_turn_to_end():
    boat, _ = await run([row(1), "y", "d"])
    assert acted(boat) == []


async def test_v_opens_the_sandbox_diff_and_f4_closes_it():
    from harbor.diff_pane import DiffPane

    async def check(app, pilot):
        await app.workers.wait_for_complete()
        await pilot.pause()
        log = app.query_one(DiffPane).query_one(RichLog)
        app.seen = [line.text for line in log.lines]
        await pilot.press("f4")
        await pilot.pause()
        app.seen.append(dict(app.query_one(Panes).open))
    _, seen = await run([row(1), "v", check], inspect=lambda app: app.seen)
    assert seen == ["### /home/user/harbor (against origin/main)", "+added line",
                    "-removed line", {}]


async def test_v_needs_a_running_sandbox():
    _, open_panes = await run([row(2), "v"], inspect=lambda app: dict(app.query_one(Panes).open))
    assert open_panes == {}
