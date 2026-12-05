
import pytest

from harbor.boat import LiveLink
from harbor.live import Listener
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
    def __init__(self, note=""):
        self.calls, self.note = [], note

    def connect_live(self, url, token):
        self.calls.append(("connect_live", url, len(token) >= 32))
        return LiveLink("wh_1", "whsec_1", otel=not self.note, note=self.note)

    def disconnect_live(self, link):
        self.calls.append(("disconnect_live", link.webhook_id))


def feed(boat, fail=False):
    tunnels = []

    def tunnel(port):
        tunnels.append(FakeTunnel(port, fail))
        return tunnels[-1]
    return LiveFeed(boat, Listener(print, print), tunnel), tunnels


def test_start_opens_a_tunnel_registers_it_and_arms_the_receiver():
    boat = FakeBoat()
    live, tunnels = feed(boat)
    assert live.start() == ""
    try:
        assert boat.calls == [("connect_live", URL, True)]
        assert live.receiver.secret == "whsec_1" and tunnels[0].port == live.receiver.port
    finally:
        live.stop()
    assert boat.calls[-1] == ("disconnect_live", "wh_1") and tunnels[0].stopped


def test_start_passes_on_why_otel_is_off():
    live, _ = feed(FakeBoat(note="OTel already goes to otlp.datadoghq.com"))
    try:
        assert "datadoghq" in live.start()
    finally:
        live.stop()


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
