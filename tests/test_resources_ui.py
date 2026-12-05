"""Saved snapshots and webhooks: the screens for Boat's resources."""

from app_helpers import (
    OFF,
    acted,
    choose,
    into_agent,
    into_sleeper,
    rows,
    run,
    screen_name,
)
from textual.widgets import Input


async def test_b_saves_the_agents_sandbox_replacing_the_old_snapshot_of_that_name():
    async def save(app, pilot):
        await pilot.press("b")
        await pilot.pause()
        app.seen = app.screen.query_one(Input).value, str(app.screen.query_one("Label").render())
        await pilot.press("enter")
    boat, (filled, question) = await run([into_sleeper, save], inspect=lambda app: app.seen)
    assert filled == "base" and "replaces it" in question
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
