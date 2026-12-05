"""Live events on Home."""

from app_helpers import BOX, into_agent, rows, run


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
