"""Live events on Home: a webhook refreshes it at once, instead of on the next poll."""

import asyncio
import threading

from app_helpers import FakeBoat, run

from harbor.config import Settings


async def test_a_live_event_refreshes_home_at_once(monkeypatch):
    feeds = []

    class FakeFeed:
        def __init__(self, boat, on_event):
            self.on_event = on_event
            feeds.append(self)

        def start(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr("harbor.app.LiveFeed", FakeFeed)
    boat, loads = FakeBoat(), []
    boxes = boat.boxes
    boat.boxes = lambda: loads.append(1) or boxes()

    async def event(app, pilot):  # the receiver calls back on its own thread
        app.before = len(loads)
        thread = threading.Thread(target=feeds[0].on_event, args=(None,))
        thread.start()
        await asyncio.to_thread(thread.join)  # keep the UI loop free for call_from_thread
    _, (before, after) = await run(
        [event], inspect=lambda app: (app.before, len(loads)), boat=boat,
        settings=Settings(auto_stop_minutes=30, live_events=True))
    assert after == before + 1
