"""One run's live feed: the receiver, its tunnel, and Boat's registration of it.

Started when the config says `live_events = true`, stopped when Harbor quits.
A failed start leaves nothing running and nothing registered.
"""

import secrets

from harbor.boat import Boat, LiveLink
from harbor.live import Listener, Receiver
from harbor.tunnel import Tunnel


class LiveFeed:
    def __init__(self, boat: Boat, listener: Listener, tunnel=Tunnel):
        self.boat, self.listener, self.make_tunnel = boat, listener, tunnel
        self.receiver: Receiver | None = None
        self.tunnel = None
        self.link: LiveLink | None = None

    def start(self) -> str:
        """Open the tunnel and register it. Returns a note when OTel stays off."""
        token = secrets.token_urlsafe(32)  # OTel must send this; it lives only in memory
        self.receiver = Receiver(self.listener, token)
        self.receiver.start()
        try:
            self.tunnel = self.make_tunnel(self.receiver.port)
            url = self.tunnel.start()
            self.link = self.boat.connect_live(url, token)
        except Exception:
            self.stop()
            raise
        self.receiver.secret = self.link.secret
        return self.link.note

    def stop(self) -> None:
        """Unregister, close the tunnel, stop listening. Each step runs even if one fails."""
        if self.link:
            try:
                self.boat.disconnect_live(self.link)
            except Exception:  # noqa: BLE001, S110 - quitting must not hang on Boat
                pass
            self.link = None
        if self.tunnel:
            self.tunnel.stop()
            self.tunnel = None
        if self.receiver:
            self.receiver.stop()
            self.receiver = None
