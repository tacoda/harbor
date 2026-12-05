from datetime import UTC, datetime
from inspect import iscoroutinefunction

from textual.widgets import Input, RichLog, Select, Static

from harbor.app import Harbor
from harbor.config import Settings
from harbor.console import Console
from harbor.core import (
    Agent,
    Artifact,
    Box,
    Environment,
    Line,
    Order,
    OtelExport,
    Result,
    Snapshot,
    SshTarget,
    Webhook,
)
from harbor.message_bar import MessageBar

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

    def events(self, box_id, agent_id):
        return [Line("prompt", "fix tests"), Line("response", "done")]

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


# Home


async def test_home_lists_every_agent_with_what_it_is_doing():
    _, (cards, lines) = await run([], boat=FakeBoat(IDLE), inspect=lambda app: (
        [str(app.query_one(f"#metric-{i}", Static).render()).split("\n")[0] for i in range(3)],
        rows(app, "#agents")))
    assert cards == ["0", "2", "n/a"]
    assert lines[0].startswith("? asks  codex  fix tests  tacoda/harbor")
    assert lines[1].startswith("? asks, stopped  codex  write docs")


async def test_n_starts_an_agent_with_its_own_sandbox_and_auto_stop():
    boat, _ = await run(["n", choose("provider", "codex"), tuple("tacoda/harbor"), "tab", "tab",
                         tuple("gpt-5"), "tab", tuple("go"), "enter"])
    assert acted(boat) == [("start_agent", Order(prompt="go", provider="codex", model="gpt-5",
                                                 repo="tacoda/harbor"), 1800)]


async def test_new_agents_start_from_the_configured_snapshot_or_the_one_chosen():
    steps = ["n", choose("provider", "pi"), "tab", "tab", "tab", tuple("go"), "enter"]
    boat, _ = await run(steps, settings=Settings(auto_stop_minutes=30, snapshot="base"))
    boat2, offered = await run(["n", choose("snapshot", "tools"), *steps[1:]],
                               inspect=lambda app: app.snapshots)
    assert acted(boat)[0][1].snapshot == "base" and acted(boat2)[0][1].snapshot == "tools"
    assert offered == ["base", "tools"]  # only ready ones


async def test_a_new_agent_gets_its_repos_setup_command_from_the_config():
    from harbor.config import RepoCommands
    settings = Settings(auto_stop_minutes=30, repo={"tacoda/kiln": RepoCommands("make setup")})
    boat, _ = await run(["n", choose("repo", "tacoda/kiln"), choose("provider", "pi"),
                         "tab", "tab", "tab", tuple("go"), "enter"],
                        repos=["tacoda/harbor", "tacoda/kiln"], settings=settings)
    assert acted(boat)[0][1].setup == "make setup"


async def test_the_agent_form_needs_a_provider_and_a_good_repo():
    boat, _ = await run(["n", "tab", "tab", "tab", tuple("hi"), "enter", "escape",
                         "n", choose("provider", "pi"), tuple("not a repo"), "tab", "tab",
                         "tab", tuple("go"), "enter"])
    assert acted(boat) == []


async def test_repo_comes_from_the_gh_list():
    boat, _ = await run(["n", choose("repo", "tacoda/kiln"), choose("provider", "pi"),
                         "tab", "tab", "tab", tuple("go"), "enter"],
                        repos=["tacoda/harbor", "tacoda/kiln"])
    assert acted(boat)[0][1].repo == "tacoda/kiln"


async def test_home_shows_inbox_keys_only_while_the_inbox_has_focus():
    def agents(app):
        app.query_one("#agents").focus()
    _, inbox_keys = await run([into_inbox], inspect=footer)
    _, keys = await run([agents], inspect=footer)
    assert {"y", "d", "p", "x", "n", "q"} <= inbox_keys
    # On the agent list, the keys are the highlighted agent's: it's working
    assert {"t", "i", "c", "x", "n", "q"} <= keys and not {"y", "d", "r"} & keys


# The agent view


def focused(app):
    return app.focused.id if app.focused else None


async def test_enter_moves_into_the_agents_results_and_escape_back_to_the_list():
    _, seen = await run([into_agent, lambda app: setattr(app, "seen", [focused(app)]),
                         "escape"], inspect=lambda app: app.seen + [focused(app)])
    assert seen == ["result-list", "agents"]


async def test_the_details_follow_the_agent_list_cursor():
    def down(app):
        app.query_one("#agents").focus()
    async def move(app, pilot):
        await pilot.press("down")
        app.seen = app.details.target.box.id
    _, target = await run([down, move], inspect=lambda app: app.seen)
    assert target == OFF


async def test_a_working_agent_can_be_steered_and_stopped():
    boat, keys = await run([into_agent, "t", tuple("this way"), "enter", "i"], inspect=footer)
    assert acted(boat) == [("steer", BOX, AGENT, "this way"), ("interrupt", BOX, AGENT)]
    assert {"t", "i"} <= keys and not {"y", "d", "r"} & keys


async def test_y_d_p_r_answer_a_waiting_agent_waking_its_sandbox():
    boat, keys = await run([into_agent, "y", "d", tuple("too risky"), "enter", "p",
                            tuple("use v2"), "enter", "r"], boat=FakeBoat(IDLE), inspect=footer)
    assert [call[3] for call in acted(boat)] == [
        "Approved. Go ahead.", "Denied. Don't do that. too risky", "use v2",
        "Continue where you left off."]
    assert ("wake", BOX) in boat.calls
    assert {"y", "d", "r"} <= keys and not {"t", "i"} & keys


async def test_messaging_a_sleeping_agent_wakes_its_sandbox_first():
    async def say(app, pilot):
        app.screen.query_one(MessageBar).focus_input()
        await pilot.press(*"hello", "enter")
    boat, _ = await run([into_sleeper, say])
    assert boat.calls[0] == ("wake", OFF) and boat.calls[1][0] == "prompt"


async def test_results_list_every_reply_and_enter_shows_one():
    async def open_first(app, pilot):
        app.screen.query_one("#result-list").highlighted = 0
        await pilot.press("enter")
        await pilot.pause()
    _, (lines, name) = await run(
        [into_agent, lambda app: setattr(app, "seen", rows(app, "#result-list")), open_first],
        inspect=lambda app: (app.seen, screen_name(app)))
    assert lines[0].startswith("12:05  Should I also update the docs?")
    assert name == "ResultScreen"


async def test_the_message_bar_sends_or_steers_and_f8_interrupts():
    async def say(app, pilot):
        app.screen.query_one(MessageBar).focus_input()
        await pilot.press(*"more", "enter", "f8")
    boat, _ = await run([into_agent, say])
    assert acted(boat) == [("steer", BOX, AGENT, "more"), ("interrupt", BOX, AGENT)]


async def test_logs_show_the_conversation_and_commands_without_waking():
    async def logs(app, pilot):
        await pilot.press("l")
        await app.workers.wait_for_complete()
        await pilot.pause()
        log = app.screen.query_one("#log-view", RichLog)
        app.seen = "\n".join(line.text for line in log.lines)
    boat, text = await run([into_sleeper, logs], inspect=lambda app: app.seen)
    assert "› fix tests" in text and "done" in text and "git status" in text
    assert boat.calls == []  # reading logs never wakes the sandbox


async def test_artifacts_wake_the_sandbox_and_hold_only_what_it_made():
    async def look(app, pilot):
        from harbor.artifacts_pane import ArtifactsPane
        await pilot.press("v")
        await app.workers.wait_for_complete()
        await pilot.pause()
        pane = app.screen.query_one(ArtifactsPane)
        app.seen = [[(a.kind, a.title) for a in pane.items]]
        pane.query_one("OptionList").highlighted = 1
        await app.workers.wait_for_complete()
        await pilot.pause()
        app.seen.append("\n".join(line.text for line in pane.query_one(RichLog).lines))
    boat, (kinds, file) = await run([into_sleeper, look], inspect=lambda app: app.seen)
    assert kinds == [("diff", "harbor"), ("file", "harbor/app.py"), ("image", "/tmp/home.png")]
    assert "print('hi')" in file and ("wake", OFF) in boat.calls


async def test_opening_an_agent_does_not_wake_its_sandbox():
    boat, _ = await run([into_sleeper])
    assert boat.calls == []


async def test_x_closes_the_agent_and_deletes_its_sandbox_after_confirming():
    boat, name = await run([into_agent, "x", "enter", "x", "n", "x", "escape", "x", "y"],
                           inspect=screen_name)
    assert acted(boat) == [("delete", BOX)] and name == "Screen"


async def test_close_names_unpushed_changes_and_the_button_closes_it():
    async def look(app, pilot):
        await pilot.press("x")
        await app.workers.wait_for_complete()
        await pilot.pause()
        label = app.screen.query_one("Label")
        app.seen = str(label.render()), label.size.width, label.parent.content_region.width
        await pilot.click("#yes")
        await pilot.pause()
    boat, (question, width, room) = await run([into_agent, look], inspect=lambda app: app.seen)
    assert "Unpushed changes in: harbor." in question and acted(boat) == [("delete", BOX)]
    assert width <= room  # the question wraps inside the dialog instead of being cut off


async def test_S_saves_the_agents_sandbox_as_a_snapshot_and_waits_for_it():
    async def save(app, pilot):
        await pilot.press("b")
        await pilot.pause()
        app.seen = app.screen.query_one(Input).value
        await pilot.press("enter")
    boat, filled = await run([into_sleeper, save], inspect=lambda app: app.seen)
    assert filled == "base"
    assert boat.calls == [("save_snapshot", OFF, "base"), ("wait_snapshot", "base")]


async def test_S_refuses_a_name_boat_would_refuse():
    boat, _ = await run([into_agent, "S", ("space", "X"), "enter"])
    assert boat.calls == []


async def test_S_on_home_lists_snapshots_and_enter_starts_an_agent_from_one():
    def rows_and_form(app):
        app.seen = rows(app, "#snapshot-list")
    steps = ["S", rows_and_form, "enter", choose("provider", "pi"), "tab", "tab", "tab",
             tuple("go"), "enter"]
    boat, listed = await run(steps, inspect=lambda app: app.seen)
    assert [row.split("  ")[1] for row in listed] == ["base", "tools", "half"]
    assert acted(boat)[-1][1].snapshot == "base"


async def test_a_snapshot_still_saving_cannot_start_an_agent():
    async def pick_saving(app, pilot):
        app.screen.query_one("#snapshot-list").highlighted = 2
        await pilot.press("enter")
    _, name = await run(["S", pick_saving], inspect=screen_name)
    assert name == "SnapshotsScreen"


async def test_x_deletes_a_snapshot_after_confirming():
    boat, _ = await run(["S", "x", "escape", "x", "y"])
    assert acted(boat) == [("delete_snapshot", "base")]


def open_tools(app):
    """Highlight the tools environment, so Enter opens it."""
    app.screen.query_one("#environment-list").highlighted = 1


async def test_E_lists_environments_by_name_and_never_shows_values():
    def look(app):
        app.seen = rows(app, "#environment-list")
    _, listed = await run(["E", look], inspect=lambda app: app.seen)
    assert listed[0].startswith("● base  default  v1  2 sandboxes  passes nothing")
    assert listed[1] == "○ tools  v3  passes github, secrets  1 variable  1 file"


async def test_n_creates_a_safe_environment_and_x_deletes_one_after_confirming():
    boat, _ = await run(["E", "n", tuple("scratch"), "enter", open_tools, "x", "y"])
    assert acted(boat) == [("create_environment", "scratch"), ("delete_environment", "e2")]


async def test_one_environment_sets_a_masked_variable_and_removes_a_file():
    async def masked(app, pilot):
        await pilot.press("a", *"RTK_MODE", "enter")
        await pilot.pause()
        app.seen = app.screen.query_one(Input).password
        await pilot.press(*"lean", "enter")
    async def remove_file(app, pilot):
        app.screen.query_one("#environment-items").highlighted = 1
        await pilot.press("x", "y")
    boat, masked_input = await run(["E", open_tools, "enter", masked, remove_file],
                                   inspect=lambda app: app.seen)
    assert masked_input is True
    assert acted(boat) == [("set_variable", "e2", "RTK_MODE", "lean"),
                           ("delete_secret_file", "e2", ".npmrc")]


async def test_a_secret_file_is_uploaded_from_a_local_path(tmp_path):
    (tmp_path / "npmrc").write_text("//registry/:_authToken=x")
    boat, _ = await run(["E", open_tools, "enter", "f", tuple(".npmrc"), "enter",
                         tuple(str(tmp_path / "npmrc")), "enter"])
    assert acted(boat) == [("set_secret_file", "e2", ".npmrc", "//registry/:_authToken=x")]


async def test_s_flips_safe_after_confirming_and_u_upgrades_its_sandboxes():
    boat, _ = await run(["E", open_tools, "enter", "s", "y", "u"])
    assert acted(boat) == [("set_safe", "e2", True), ("upgrade_environment", "e2")]


async def test_new_agents_join_the_configured_environment_or_the_one_chosen():
    steps = ["n", choose("provider", "pi"), "tab", "tab", "tab", tuple("go"), "enter"]
    boat, _ = await run(steps, settings=Settings(auto_stop_minutes=30, environment="tools"))
    boat2, _ = await run(["n", choose("environment", "base"), *steps[1:]])
    assert acted(boat)[0][1].environment == "tools" and acted(boat2)[0][1].environment == "base"


async def test_live_events_show_on_home_and_load_shows_on_the_agent_line():
    from harbor.live import Gauge, LiveEvent

    def feed(app):
        app.add_event(LiveEvent("evt_1", "sandbox.degraded", BOX, "agent-fix-tests",
                                reason="disk 95% full"))
        app.set_gauges([Gauge(BOX, "boat.sandbox.cpu.utilization", 0.5)])
    def look(app):
        app.seen = rows(app, "#events"), rows(app, "#agents")[0]
    _, (events, first) = await run([feed, look], inspect=lambda app: app.seen)
    assert events[0].endswith("▲ degraded  agent-fix-tests  disk 95% full")
    assert "cpu 50%" in first or first.endswith("…")  # the left column may cut it short


async def test_an_open_agents_view_shows_its_sandbox_load():
    from harbor.live import Gauge

    def feed(app):
        app.set_gauges([Gauge(BOX, "boat.sandbox.memory.utilization", 0.4)])
    _, line = await run([into_agent, feed],
                        inspect=lambda app: str(app.query_one("#agent-info").render()))
    assert line.endswith("mem 40%")


async def test_without_live_events_home_has_no_events_panel():
    _, shown = await run([], inspect=lambda app: app.query_one("#events").display)
    assert shown is False


async def test_W_lists_webhooks_and_the_otel_export():
    def look(app):
        app.seen = rows(app, "#hook-list")
    _, listed = await run(["W", look], inspect=lambda app: app.seen)
    assert listed[0] == "webhook  ci  https://ci.example.com/boat  6 events"
    assert listed[1].endswith("(Harbor's live events)")
    assert listed[2] == "otel     https://otlp.example.com  ▲ 401 from collector"


async def test_a_new_webhooks_secret_shows_once_with_a_way_to_copy_it():
    def look(app):
        app.seen = screen_name(app), app.screen.copy_text()
    boat, (name, text) = await run(["W", "n", tuple("ci2"), "enter",
                                    tuple("https://ci.example.com/b2"), "enter", look],
                                   inspect=lambda app: app.seen)
    assert acted(boat) == [("add_webhook", "ci2", "https://ci.example.com/b2")]
    assert name == "ResultScreen" and "whsec_new" in text


async def test_r_rotates_and_x_deletes_a_webhook_after_confirming():
    boat, _ = await run(["W", "r", "y", "escape", "x", "y"])
    assert acted(boat) == [("rotate_webhook", "wh_1"), ("delete_webhook", "wh_1")]


async def test_o_sets_the_otel_export_with_a_masked_header_and_x_on_it_removes_it():
    def otel_row(app):
        app.screen.query_one("#hook-list").highlighted = 2
    boat, _ = await run(["W", "o", tuple("https://otlp.datadoghq.com"), "enter",
                         tuple("dd-api-key=k"), "enter", otel_row, "x", "y"])
    assert acted(boat) == [("set_telemetry", "https://otlp.datadoghq.com", {"dd-api-key": "k"}),
                           ("delete_telemetry",)]


def into_inbox(app):
    app.query_one("#inbox").focus()


async def test_the_inbox_sits_on_top_of_home_and_counts_on_its_card():
    def look(app):
        app.seen = rows(app, "#inbox"), str(app.query_one("#metric-1").render())
    _, (items, card) = await run([look], inspect=lambda app: app.seen)
    assert items == ["12:05  ? asks  agent-docs  Should I also update the docs?"]
    assert card.startswith("1") and "in inbox" in card


async def test_y_on_an_inbox_item_approves_that_agent_and_waking_its_sandbox():
    boat, _ = await run([into_inbox, "y"])
    assert boat.calls[0] == ("wake", OFF) and boat.calls[1][3] == "Approved. Go ahead."


async def test_d_and_p_on_an_inbox_item_answer_that_agent():
    boat, _ = await run([into_inbox, "d", tuple("no"), "enter", "p", tuple("try v2"), "enter"])
    assert [call[3] for call in acted(boat)] == ["Denied. Don't do that. no", "try v2"]


async def test_x_dismisses_an_item_and_it_stays_dismissed(tmp_path):
    from harbor.inbox import load_dismissed
    _, shown = await run([into_inbox, "x"], inspect=lambda app: app.query_one("#inbox").display)
    assert shown is False and len(load_dismissed(tmp_path / "inbox.json")) == 1
    _, again = await run([], inspect=lambda app: app.query_one("#inbox").display)
    assert again is False


async def test_enter_on_an_inbox_item_opens_its_agent():
    _, target = await run([into_inbox, "enter"], inspect=lambda app: app.details.target.box.id)
    assert target == OFF


async def test_right_bracket_opens_the_next_agent_with_an_inbox_item():
    _, target = await run([into_agent, "right_square_bracket"],
                          inspect=lambda app: app.details.target.box.id)
    assert target == OFF


async def test_a_finished_snapshot_save_lands_in_the_inbox():
    def home(app):
        app.seen = rows(app, "#inbox")
    _, items = await run([into_agent, "b", "enter", home], inspect=lambda app: app.seen)
    assert any("◆ saved snapshot  base is ready" in row for row in items)


async def test_s_on_the_artifacts_tab_saves_the_highlighted_artifact(tmp_path):
    async def save(app, pilot, index):
        from harbor.artifacts_pane import ArtifactsPane
        pane = app.query_one(ArtifactsPane)
        pane.query_one("OptionList").highlighted = index
        pane.focus_list()
        await pilot.press("s")
        await app.workers.wait_for_complete()
    async def save_diff_and_file(app, pilot):
        await pilot.press("v")
        await app.workers.wait_for_complete()
        await save(app, pilot, 0)
        await save(app, pilot, 1)
    await run([into_agent, save_diff_and_file])
    saved = tmp_path / "downloads"
    assert (saved / "harbor.diff").read_text().startswith("### /home/user/harbor")
    assert (saved / "app.py").read_bytes() == b"PNG"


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
        await into_agent(app, pilot)
        await pilot.press("c")
        await pilot.pause()
        app.seen.append(isinstance(app.focused, Console))
    _, seen = await run([into_agent, "c", check], inspect=lambda app: app.seen)
    assert seen == [True, "Screen", True]


async def test_the_shell_wakes_the_sandbox_and_pins_the_host(monkeypatch):
    monkeypatch.setattr("harbor.app.public_key", lambda key: "ssh-ed25519 AAAA me")
    monkeypatch.setattr("harbor.app.pin", lambda target: True)
    monkeypatch.setattr("harbor.agent_view.AgentDetails.attach",
                        lambda self, box_id, console: setattr(self.app, "argv", console.argv))
    boat = FakeBoat()
    boat.ssh = lambda box_id, key: (boat.calls.append(("ssh", box_id, key)) or
                                    SshTarget("1.2.3.4", 22, "user", "ssh-ed25519 HOST"))
    _, argv = await run([into_sleeper, "c"], boat=boat, inspect=lambda app: app.argv)
    assert boat.calls == [("wake", OFF), ("ssh", OFF, "ssh-ed25519 AAAA me")]
    assert argv[-1] == "user@1.2.3.4" and "StrictHostKeyChecking=yes" in argv


def desktop_boat(monkeypatch, url="https://desk.example/abc"):
    opened = []
    monkeypatch.setattr("harbor.app.webbrowser.open", opened.append)
    boat = FakeBoat()
    boat.desktop_url = lambda box_id: boat.calls.append(("desktop", box_id)) or url
    return boat, opened


async def test_o_wakes_the_agents_sandbox_and_opens_its_desktop(monkeypatch):
    boat, opened = desktop_boat(monkeypatch)
    await run([into_sleeper, "o"], boat=boat)
    assert boat.calls == [("wake", OFF), ("desktop", OFF)]
    assert opened == ["https://desk.example/abc"]


async def test_the_palette_opens_the_agents_desktop(monkeypatch):
    boat, opened = desktop_boat(monkeypatch)
    await run([into_agent, lambda app: None, find_step("desktop")], boat=boat)
    assert ("desktop", BOX) in boat.calls and opened == ["https://desk.example/abc"]


async def test_the_desktop_is_not_asked_for_when_the_sandbox_will_not_wake(monkeypatch):
    boat, opened = desktop_boat(monkeypatch)
    boat.wake = lambda box_id: (_ for _ in ()).throw(RuntimeError("archived for good"))
    await run([into_sleeper, "o"], boat=boat)
    assert boat.calls == [] and opened == []


async def test_C_copies_what_the_screen_shows(monkeypatch):
    copied = []
    monkeypatch.setattr(Harbor, "copy_to_clipboard", lambda self, text: copied.append(text))
    monkeypatch.setattr("harbor.app.shutil.which", lambda name: None)

    async def reply(app, pilot):
        app.screen.query_one("#result-list").highlighted = 1
        await pilot.press("C", "enter")
        await pilot.pause()
    await run(["C", into_agent, reply, "C"])
    assert copied == [BOX, "I read the repo.", "I read the repo."]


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


async def test_search_opens_an_agent():
    async def agent(app, pilot):
        await find(app, pilot, "write docs")
        app.seen = [screen_name(app), app.details.target.box.id, focused(app)]
    _, seen = await run([agent], inspect=lambda app: app.seen)
    assert seen == ["Screen", OFF, "result-list"]


async def test_search_offers_shells_only_for_sandboxes_that_are_up():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "shell agent-fix-tests" in texts and "shell agent-docs" not in texts


async def test_the_palette_offers_the_agent_commands_that_fit():
    def names(app):
        return [text for text, _, _ in app.entries()]
    _, working = await run([into_agent], inspect=names)
    _, waiting = await run([into_agent], boat=FakeBoat(IDLE), inspect=names)
    assert "new agent" in working and "refresh" not in working
    assert {"steer", "interrupt", "prompt", "shell", "logs", "delete"} <= set(working)
    assert "approve" not in working
    assert {"approve", "deny", "continue"} <= set(waiting) and "steer" not in waiting


async def test_a_palette_command_runs_on_the_agent():
    async def stop(app, pilot):
        await find(app, pilot, "interrupt")
    boat, _ = await run([into_agent, stop])
    assert acted(boat) == [("interrupt", BOX, AGENT)]
