"""Home, the highlighted agent, and the palette."""

from app_helpers import (
    AGENT,
    BOX,
    IDLE,
    OFF,
    FakeBoat,
    acted,
    bash_for_ssh,
    choose,
    desktop_boat,
    find,
    find_step,
    focused,
    footer,
    into_agent,
    into_sleeper,
    rows,
    run,
    screen_name,
)
from textual.widgets import RichLog, Select

from harbor.app import Harbor
from harbor.config import Settings
from harbor.console import Console
from harbor.core import Order, SshTarget

# Home


async def test_home_lists_every_agent_with_what_it_is_doing():
    _, (title, lines) = await run([], boat=FakeBoat(IDLE), inspect=lambda app: (
        app.query_one("#agents").border_title, rows(app, "#agents")))
    assert title.startswith("Agents · 0 working")
    # The sidebar is narrow, so rows end in …; agent_row's own test checks the whole text.
    assert lines[0].startswith("? needs you  codex\nfix tests")
    assert lines[1].startswith("? needs you, stopped") and "\nwrite docs" in lines[1]


async def test_n_starts_an_agent_with_its_own_sandbox_and_auto_stop():
    boat, _ = await run(["n", choose("provider", "codex"), tuple("tacoda/harbor"), "tab", "tab",
                         tuple("gpt-5"), "tab", tuple("go"), "enter"])
    assert acted(boat) == [("start_agent", Order(prompt="go", provider="codex", model="gpt-5",
                                                 repo="tacoda/harbor"), 1800, {})]


async def test_a_new_agent_gets_its_env_and_the_configs_snapshot(monkeypatch):
    monkeypatch.setenv("CS_ACCESS_TOKEN", "t")
    settings = Settings(auto_stop_minutes=30, env=("CS_ACCESS_TOKEN",), snapshot="base")
    steps = ["n", choose("provider", "pi"), "tab", "tab", "tab", tuple("go"), "enter"]
    boat, _ = await run(steps, settings=settings)
    assert acted(boat)[0][2:] == (1800, {"CS_ACCESS_TOKEN": "t"})
    assert acted(boat)[0][1].snapshot == "base"


async def test_the_form_offers_the_ready_snapshots_and_the_order_carries_the_choice():
    boat, _ = await run(["n", choose("provider", "pi"), choose("snapshot", "base"),
                         "tab", "tab", "tab", tuple("go"), "enter"])
    assert acted(boat)[0][1].snapshot == "base"


async def test_a_new_agent_gets_its_repos_setup_command_from_the_config():
    from harbor.config import RepoCommands
    settings = Settings(auto_stop_minutes=30, repo={"tacoda/kiln": RepoCommands("make setup")})
    boat, _ = await run(["n", choose("repo", "tacoda/kiln"), choose("provider", "pi"),
                         "tab", "tab", "tab", tuple("go"), "enter"],
                        repos=["tacoda/harbor", "tacoda/kiln"], settings=settings)
    assert acted(boat)[0][1].setup == "make setup"


async def test_the_repo_list_starts_on_none_and_fills_in_when_gh_answers():
    def late(app):
        app.repos = []  # still loading when the form opens
    def arrive(app):
        app.repos_loaded(["tacoda/harbor", "tacoda/kiln"])
    def look(app):
        field = app.screen.query_one("#repo", Select)
        app.seen = field.value, [str(prompt) for prompt, _ in field._options]
    boat, (value, offered) = await run(
        [late, "n", arrive, look, choose("provider", "pi"), "tab", "tab", "tab", tuple("go"),
         "enter"], inspect=lambda app: app.seen)
    assert value == "" and offered[0] == "none"
    assert "kiln · tacoda" in offered
    assert acted(boat)[0][1].repo == ""  # none stays the default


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


async def test_t_steers_a_working_agent_in_a_dialog_and_i_interrupts_it():
    def dialog(app):
        app.seen = screen_name(app)
    boat, keys = await run([into_agent, "t", dialog, tuple("this way"), "enter", "i"],
                           inspect=footer)
    assert acted(boat) == [("steer", BOX, AGENT, "this way"), ("interrupt", BOX, AGENT)]
    assert {"p", "t", "i"} <= keys and not {"y", "d", "r"} & keys


async def test_p_prompts_in_a_dialog_resuming_the_sandbox():
    def dialog(app):
        app.seen = screen_name(app)
    boat, (name, keys) = await run([into_agent, "p", dialog, tuple("use v2"), "enter"],
                                   boat=FakeBoat(IDLE),
                                   inspect=lambda app: (app.seen, footer(app)))
    assert name == "Ask" and [call[3] for call in acted(boat)] == ["use v2"]
    assert ("wake", BOX) in boat.calls
    assert not {"i", "t"} & keys  # nothing running to interrupt or steer


async def test_with_nothing_highlighted_the_right_pane_says_what_to_do():
    class Empty(FakeBoat):
        def boxes(self):
            return []
    _, (text, tabs) = await run([], boat=Empty(), inspect=lambda app: (
        str(app.query_one("#agent-info").render()), app.query_one("#tabs").display))
    assert text == "Start an agent with n, or select one in Agents."
    assert tabs is False


async def test_prompting_a_stopped_agent_resumes_its_sandbox_first():
    boat, _ = await run([into_sleeper, "p", tuple("hello"), "enter"])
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


async def test_the_transcript_never_resumes_a_stopped_sandbox():
    async def look(app, pilot):
        await pilot.press("w")
        await app.workers.wait_for_complete()
        await pilot.pause()
        app.seen = app.details.query_one('#transcript-view').text
    boat, transcript = await run([into_sleeper, look], inspect=lambda app: app.seen)
    assert "fix tests" in transcript and "done" in transcript
    assert boat.calls == []  # a stopped sandbox has no live stream, and isn't resumed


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


async def test_u_serves_the_repo_for_uat_and_shows_its_url():
    from harbor.config import RepoCommands
    settings = Settings(repo={"tacoda/harbor": RepoCommands(serve="make serve", port=8000)})
    def look(app):
        app.seen = screen_name(app), app.screen.copy_text()
    boat, (name, text) = await run([into_agent, "u", look], settings=settings,
                                   inspect=lambda app: app.seen)
    assert acted(boat) == [("serve", BOX, "~/harbor", "make serve", 8000)]
    assert ("wake", BOX) in boat.calls
    assert name == "ResultScreen" and "https://bx_23456789-8000.on.boat.dev/?_token=t" in text


async def test_u_without_a_serve_command_says_what_to_add():
    boat, _ = await run([into_agent, "u"])
    assert acted(boat) == []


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
    monkeypatch.setattr("harbor.remote.public_key", lambda key: "ssh-ed25519 AAAA me")
    monkeypatch.setattr("harbor.remote.pin", lambda target: True)
    monkeypatch.setattr("harbor.agent_view.AgentDetails.attach",
                        lambda self, box_id, console: setattr(self.app, "argv", console.argv))
    boat = FakeBoat()
    boat.ssh = lambda box_id, key: (boat.calls.append(("ssh", box_id, key)) or
                                    SshTarget("1.2.3.4", 22, "user", "ssh-ed25519 HOST"))
    _, argv = await run([into_sleeper, "c"], boat=boat, inspect=lambda app: app.argv)
    assert boat.calls == [("wake", OFF), ("ssh", OFF, "ssh-ed25519 AAAA me")]
    assert argv[-1] == "user@1.2.3.4" and "StrictHostKeyChecking=yes" in argv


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


async def test_search_opens_an_agent():
    async def agent(app, pilot):
        await find(app, pilot, "write docs")
        app.seen = [screen_name(app), app.details.target.box.id, focused(app)]
    _, seen = await run([agent], inspect=lambda app: app.seen)
    assert seen == ["Screen", OFF, "result-list"]


async def test_search_offers_shells_only_for_sandboxes_that_are_up():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "console agent-fix-tests" in texts and "console agent-docs" not in texts


async def test_the_palette_offers_the_agent_commands_that_fit():
    def names(app):
        return [text for text, _, _ in app.entries()]
    _, working = await run([into_agent], inspect=names)
    _, waiting = await run([into_agent], boat=FakeBoat(IDLE), inspect=names)
    assert "new agent" in working and "refresh" not in working
    assert {"interrupt", "steer", "prompt", "console", "transcript", "delete"} <= set(working)
    assert "prompt" in waiting and not {"interrupt", "steer"} & set(waiting)
    assert not {"approve", "deny", "continue"} & set(working + waiting)


async def test_a_palette_command_runs_on_the_agent():
    async def stop(app, pilot):
        await find(app, pilot, "interrupt")
    boat, _ = await run([into_agent, stop])
    assert acted(boat) == [("interrupt", BOX, AGENT)]


async def test_the_palette_holds_only_harbors_commands():
    from textual.command import CommandList

    async def search(app, pilot):
        await pilot.press("slash")
        await pilot.pause()
        await pilot.press(*"theme")
        await pilot.pause(0.3)
        found = app.screen.query_one(CommandList)
        app.seen = [str(found.get_option_at_index(i).prompt) for i in range(found.option_count)]
    _, hits = await run([into_agent, search], inspect=lambda app: app.seen)
    assert not any("theme" in hit.lower() for hit in hits)


async def test_the_transcript_streams_live_without_tool_output_and_redraws_what_changes():
    async def watch(app, pilot):
        await pilot.press("w")
        await app.workers.wait_for_complete()
        await pilot.pause()
        app.seen = app.details.copy_text()
    _, text = await run([into_agent, watch], inspect=lambda app: app.seen)
    assert "fix tests" in text and "done" in text
    assert text.count("Looking at it") == 1 and "Look\n" not in text
    assert text.count("⚙ Bash · ls") == 1 and "README.md" not in text


async def test_an_agents_logs_are_saved_when_its_turn_is_over(tmp_path):
    await run([], boat=FakeBoat(IDLE))
    agent_log = (tmp_path / "logs" / "agent-fix-tests" / "agent.log").read_text()
    assert "README.md" in agent_log  # tool output is in the saved log
    assert (tmp_path / "logs" / "agent-docs" / "boat.log").exists()


async def test_logs_are_saved_before_a_sandbox_is_deleted(tmp_path):
    boat, _ = await run([into_agent, "x", "y"])
    assert ("delete", BOX) in acted(boat)
    assert (tmp_path / "logs" / "agent-fix-tests" / "agent.log").exists()


async def test_the_default_theme_is_gruvbox():
    _, theme = await run([], inspect=lambda app: app.theme)
    assert theme == "gruvbox"


# Snapshots and the base image

async def test_S_lists_saved_snapshots_and_escape_returns():
    async def look(app, pilot):
        await app.workers.wait_for_complete()
        await pilot.pause()
        app.seen = [str(row.prompt) for row in app.screen.query_one("#snapshot-list").options]
    _, seen = await run(["S", look, "escape"],
                        inspect=lambda app: app.seen + [screen_name(app)])
    assert "base" in seen[0] and seen[-1] == "Screen"


async def test_x_on_a_snapshot_deletes_it_after_confirming():
    boat, _ = await run(["S", "x", "y"])
    assert ("delete_snapshot", "base") in boat.calls


async def test_rebuild_base_asks_first_then_builds_and_reloads(tmp_path):
    from pathlib import Path
    script = Path(tmp_path) / "base.sh"
    script.write_text("make tools\n")
    settings = Settings(base=str(script), snapshot="base")

    async def answer(app, pilot):
        await pilot.press("y")
        await app.workers.wait_for_complete()
        await pilot.pause()
        await app.workers.wait_for_complete()

    def look(app):
        app.seen = [call[0] for call in app.boat.calls]

    boat, _ = await run([lambda app: app.action_rebuild_base(), answer, look],
                        settings=settings)
    assert [c[0] for c in boat.calls] == ["build_box", "save_snapshot", "delete"]


