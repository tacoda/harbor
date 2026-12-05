"""Saved snapshots and webhooks: the screens for Boat's resources."""

from app_helpers import (
    OFF,
    acted,
    into_sleeper,
    rows,
    run,
    screen_name,
)


async def test_b_saves_the_agents_sandbox_as_the_new_base_after_confirming():
    async def save(app, pilot):
        await pilot.press("b")
        await pilot.pause()
        app.seen = str(app.screen.query_one("Label").render())
        await pilot.press("y")
    boat, question = await run([into_sleeper, save], inspect=lambda app: app.seen)
    assert "new base" in question and "replaced" in question
    assert boat.calls == [("save_snapshot", OFF, "base"), ("wait_snapshot", "base")]


async def test_S_on_home_lists_the_saved_snapshots():
    _, listed = await run(["S"], inspect=lambda app: rows(app, "#snapshot-list"))
    assert [row.split("  ")[1] for row in listed] == ["base", "tools", "half"]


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
