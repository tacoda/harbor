import tempfile
from inspect import iscoroutinefunction
from pathlib import Path

from textual.widgets import Input, RichLog, Select, Static

from harbor.app import Harbor
from harbor.config import Settings
from harbor.console import Console
from harbor.conversation import Conversation
from harbor.core import Agent, Artifact, Box, Line, Order, Snapshot, SshTarget, Update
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

    def snapshots(self):
        saved = [Snapshot(c[2], "ready", BOX) for c in self.calls if c[0] == "save_snapshot"]
        return [Snapshot("tacoda-base", "ready", BOX), Snapshot("half", "saving", BOX)] + saved

    def stream(self, box_id, agent_id):
        yield Update("ev:1", Line("prompt", "fix tests"))
        yield Update("msg:1", Line("response", "do"), append=True)
        yield Update("msg:1", Line("response", "ne"), append=True)


async def run(steps, inspect=lambda app: None, boat=None, repos=None):
    boat = boat or FakeBoat()
    hidden = Hidden(Path(tempfile.mkdtemp()) / "hidden.json")
    app = Harbor(boat, Settings(), poll_seconds=999, hidden=hidden)
    app.snapshot_every = 0
    app.load_repos = lambda: (setattr(app, "repos", repos or []),
                              setattr(app, "snapshots", boat.snapshots()))  # no gh in tests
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
    return "\n".join(line.text for line in app.query_one(Conversation).query_one(RichLog).lines)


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
    assert acted(boat) == [("create", "api", "")]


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


async def test_highlighting_an_agent_streams_its_conversation_inline():
    _, (shown, panes, text) = await run([row(1)], inspect=lambda app: (
        app.query_one(Conversation).display, app.query_one(Panes).display, log_text(app)))
    assert shown and not panes and text == "› fix tests\ndone"


async def test_a_sandbox_row_hides_the_conversation():
    _, shown = await run([row(1), row(0)], inspect=lambda app: app.query_one(Conversation).display)
    assert not shown


async def test_f8_in_the_message_box_interrupts_and_esc_goes_back_to_the_list():
    boat, focused = await run([row(1), "enter", "f8", "escape"],
                              inspect=lambda app: app.focused.id)
    assert acted(boat) == [("interrupt", BOX, AGENT)] and focused == "sandboxes"


async def test_search_puts_the_cursor_in_the_agents_message_box():
    async def step(app, pilot):
        await find(app, pilot, "agent codex")
    _, (key, focused) = await run([step], inspect=lambda app: (
        app.target.key, isinstance(app.focused, Input)))
    assert key == (BOX, AGENT) and focused


async def test_f2_moves_between_panes(monkeypatch):
    bash_for_ssh(monkeypatch)

    async def cycle(app, pilot):
        await pilot.pause(0.5)
        app.seen = [type(app.focused).__name__]
        await pilot.press("f2")
        await pilot.pause()
        app.seen.append(type(app.focused).__name__)
    _, seen = await run([row(0), "v", "escape", row(0), "enter", cycle],
                        inspect=lambda app: app.seen)
    assert seen == ["Console", "OptionList"]


async def test_enter_on_an_agent_sends_messages_inline():
    async def say(app, pilot):
        await pilot.press(*"more", "enter")
    boat, _ = await run([row(1), "enter", say])
    assert acted(boat) == [("steer", BOX, AGENT, "more")]
    idle = Agent(AGENT, "codex", None, running=False)
    boat, _ = await run([row(1), "enter", say], boat=FakeBoat(idle))
    assert by_id(acted(boat)) == [("prompt", BOX, AGENT, "more")]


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


async def test_search_offers_shells_only_for_running_sandboxes():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "shell web" in texts and "shell old" not in texts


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


def viewer_text(app):
    from harbor.artifacts_pane import ArtifactsPane
    return "\n".join(line.text for line in app.query_one(ArtifactsPane).query_one(RichLog).lines)


def pick_artifact(index):
    async def step(app, pilot):
        from harbor.artifacts_pane import ArtifactsPane
        await app.workers.wait_for_complete()
        app.query_one(ArtifactsPane).query_one("OptionList").highlighted = index
        await app.workers.wait_for_complete()
        await pilot.pause()
    return step


async def test_v_lists_artifacts_and_views_each_kind():
    async def look(app, pilot):
        from harbor.artifacts_pane import ArtifactsPane
        await app.workers.wait_for_complete()
        await pilot.pause()
        pane = app.query_one(ArtifactsPane)
        app.seen = [[(a.kind, a.title) for a in pane.items], viewer_text(app)]
        for index in (1, 3, 4):
            await pick_artifact(index)(app, pilot)
            app.seen.append(viewer_text(app))
        await pilot.press("f4")
        await pilot.pause()
        app.seen.append(dict(app.query_one(Panes).open))
    _, seen = await run([row(1), "v", look], inspect=lambda app: app.seen)
    kinds, diff, file, conversation, commands, closed = seen
    assert kinds == [("diff", "harbor"), ("file", "harbor/app.py"), ("image", "/tmp/home.png"),
                     ("conversation", "codex: fix tests"), ("commands", "commands Boat ran")]
    assert diff.startswith("### /home/user/harbor") and "print('hi')" in file
    assert conversation == "› fix tests\ndone" and "git status" in commands and closed == {}


async def test_enter_on_an_image_downloads_and_opens_it(monkeypatch):
    opened = []
    monkeypatch.setattr("harbor.artifacts_pane.webbrowser.open", opened.append)

    async def enter(app, pilot):
        await pick_artifact(2)(app, pilot)
        await pilot.press("enter")
        await app.workers.wait_for_complete()
    await run([row(0), "v", enter])
    assert len(opened) == 1 and opened[0].endswith("/harbor/home.png")


async def test_v_needs_a_running_sandbox():
    _, open_panes = await run([row(2), "v"], inspect=lambda app: dict(app.query_one(Panes).open))
    assert open_panes == {}


async def test_n_can_start_a_sandbox_from_a_ready_snapshot():
    async def options(app, pilot):
        app.seen = [v for _, v in app.screen.query_one("#snapshot", Select)._options
                    if v is not Select.NULL]
    boat, seen = await run(["n", options, choose("snapshot", "tacoda-base"), tuple("api"),
                            "enter"], inspect=lambda app: app.seen)
    assert seen == ["tacoda-base"]  # a snapshot still saving isn't offered
    assert acted(boat) == [("create", "api", "tacoda-base")]


async def test_S_saves_the_highlighted_sandbox_and_reports_when_ready():
    boat, notes = await run([row(0), "S", "s", tuple("env-test-base"), "enter"],
                            inspect=lambda app: [n.message for n in app._notifications])
    assert acted(boat) == [("save_snapshot", BOX, "env-test-base")]
    assert "Snapshot env-test-base ready" in notes


async def test_S_deletes_a_snapshot_only_with_its_exact_name():
    boat, _ = await run(["S", "x", tuple("nope"), "enter", "x", tuple("tacoda-base"), "enter"])
    assert acted(boat) == [("delete_snapshot", "tacoda-base")]


async def test_snapshot_names_follow_boats_rule():
    boat, _ = await run([row(0), "S", "s", tuple("Bad Name"), "enter"])
    assert acted(boat) == []
