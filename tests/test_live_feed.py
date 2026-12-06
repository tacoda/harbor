
import pytest

from harbor.boat import LiveLink
from harbor.live_feed import LiveFeed

URL = "https://calm-otter-12.trycloudflare.com"


class FakeTunnel:
    def __init__(self, port, fail=False):
        self.port, self.fail, self.stopped = port, fail, False

    def start(self, timeout=30):
        if self.fail:
            raise TimeoutError("cloudflared did not report a tunnel URL")
        return URL

    def stop(self):
        self.stopped = True


class FakeBoat:
    def __init__(self):
        self.calls = []

    def connect_live(self, url):
        self.calls.append(("connect_live", url))
        return LiveLink("wh_1", "whsec_1")

    def disconnect_live(self, link):
        self.calls.append(("disconnect_live", link.webhook_id))


def feed(boat, fail=False):
    tunnels = []

    def tunnel(port):
        tunnels.append(FakeTunnel(port, fail))
        return tunnels[-1]
    return LiveFeed(boat, print, tunnel), tunnels


def test_start_opens_a_tunnel_registers_it_and_arms_the_receiver():
    boat = FakeBoat()
    live, tunnels = feed(boat)
    live.start()
    try:
        assert boat.calls == [("connect_live", URL)]
        assert live.receiver.secret == "whsec_1" and tunnels[0].port == live.receiver.port
    finally:
        live.stop()
    assert boat.calls[-1] == ("disconnect_live", "wh_1") and tunnels[0].stopped


def test_a_tunnel_that_fails_leaves_nothing_running_or_registered():
    boat = FakeBoat()
    live, tunnels = feed(boat, fail=True)
    with pytest.raises(TimeoutError):
        live.start()
    assert boat.calls == [] and live.receiver is None and tunnels[0].stopped
    live.stop()  # safe to call after a failed start


def test_stop_keeps_going_when_boat_is_unreachable():
    boat = FakeBoat()
    boat.disconnect_live = lambda link: (_ for _ in ()).throw(OSError("offline"))
    live, tunnels = feed(boat)
    live.start()
    live.stop()
    assert tunnels[0].stopped and live.receiver is None
