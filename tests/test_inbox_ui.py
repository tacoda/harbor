"""The inbox and live events on Home."""

from app_helpers import BOX, OFF, acted, footer, into_agent, into_inbox, rows, run


async def test_home_shows_inbox_keys_only_while_the_inbox_has_focus():
    def agents(app):
        app.query_one("#agents").focus()
    _, inbox_keys = await run([into_inbox], inspect=footer)
    _, keys = await run([agents], inspect=footer)
    assert {"y", "d", "p", "x", "n", "q"} <= inbox_keys
    # On the agent list, the keys are the highlighted agent's: it's working
    assert {"t", "i", "c", "x", "n", "q"} <= keys and not {"y", "d", "r"} & keys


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
