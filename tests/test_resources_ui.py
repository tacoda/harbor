"""Saved snapshots, environments, and webhooks: the screens for Boat's resources."""

from app_helpers import (
    OFF,
    acted,
    choose,
    into_agent,
    into_sleeper,
    open_tools,
    rows,
    run,
    screen_name,
)
from textual.widgets import Input

from harbor.config import Settings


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
