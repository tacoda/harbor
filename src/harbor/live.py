"""Live events: Boat's sandbox webhooks, received on this machine, so Home
refreshes the moment a sandbox changes.

Boat posts them to a public HTTPS URL. Harbor listens on 127.0.0.1 and a tunnel
makes that public, so every webhook must carry Boat's signature. Nothing that
arrives is written to disk or run.
"""

import hashlib
import hmac
import json
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 1024 * 1024
MAX_AGE_SECONDS = 300  # older signed webhooks are refused (Boat's own sample uses 300)
REMEMBERED = 1000  # event ids kept to drop repeats: delivery is at least once


@dataclass(frozen=True)
class LiveEvent:
    """A sandbox lifecycle event, from a webhook."""

    id: str
    type: str  # sandbox.ready, .hydrated, .error, .archived, .degraded, .recovered
    sandbox_id: str
    sandbox_name: str = ""
    state: str = ""
    previous: str = ""
    reason: str = ""


def signature_parts(headers) -> tuple[str, str, str] | None:
    """Delivery id, timestamp, and hex signature, when all three are there and well formed."""
    delivery = headers.get("X-Ascii-Delivery") or ""
    timestamp = headers.get("X-Ascii-Timestamp") or ""
    signature = headers.get("X-Ascii-Signature") or ""
    well_formed = timestamp.isdigit() and signature.startswith("v1=")
    return (delivery, timestamp, signature.removeprefix("v1=")) if delivery and well_formed else None


def signed(headers, body: bytes, secret: str, now: float) -> bool:
    """Boat's scheme: v1=hex(HMAC-SHA256(secret, delivery.timestamp.body)), recent only."""
    parts = signature_parts(headers)
    if not parts or abs(now - int(parts[1])) > MAX_AGE_SECONDS:
        return False
    delivery, timestamp, signature = parts
    expected = hmac.new(secret.encode(), f"{delivery}.{timestamp}.".encode() + body,
                        hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def webhook_event(body: bytes) -> LiveEvent:
    event = json.loads(body)
    data = event.get("data", {})
    sandbox = data.get("sandbox", {})
    return LiveEvent(event["id"], event["type"], sandbox.get("id", ""), sandbox.get("name", ""),
                     data.get("state", ""), data.get("previousState", ""),
                     data.get("reason", ""))


class Receiver:
    """An HTTP server on 127.0.0.1 for /webhook."""

    def __init__(self, on_event: Callable[[LiveEvent], None], secret: str | None = None,
                 clock=time.time):
        self.on_event = on_event  # called on the receiver's thread
        self.secret = secret  # arrives once the webhook exists
        self.clock = clock
        self.seen: OrderedDict[str, None] = OrderedDict()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.port = self.server.server_address[1]

    def start(self) -> None:
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def event(self, event: LiveEvent) -> None:
        """Pass on each event once, however many times and ways it arrives."""
        if event.id in self.seen:
            return
        self.seen[event.id] = None
        if len(self.seen) > REMEMBERED:
            self.seen.popitem(last=False)
        self.on_event(event)

    def handle(self, path: str, headers, body: bytes) -> int:
        """Check, read, and pass on one request. Returns the HTTP status."""
        return self.webhook(headers, body) if path == "/webhook" else 404

    def webhook(self, headers, body: bytes) -> int:
        if not (self.secret and signed(headers, body, self.secret, self.clock())):
            return 401
        self.event(webhook_event(body))
        return 200

    def _handler(self):
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                if size > MAX_BODY:
                    self.drain(size)
                    status = 413
                else:
                    status = self.answer(self.rfile.read(size))
                self.send_response(status)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def drain(self, size: int) -> None:
                """Read a refused body without keeping it, so the sender sees the 413."""
                while size > 0 and (chunk := self.rfile.read(min(size, 65536))):
                    size -= len(chunk)

            def answer(self, body: bytes) -> int:
                try:
                    return receiver.handle(self.path, self.headers, body)
                except (ValueError, KeyError):
                    return 400

            def log_message(self, *args):  # keep the TUI's terminal clean
                pass

        return Handler
