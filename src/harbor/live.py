"""Live events: Boat's webhooks and OTel export, received on this machine.

Boat pushes both to a public HTTPS URL. Harbor listens on 127.0.0.1 and a
tunnel makes that public, so everything that arrives is checked first: a webhook
must carry Boat's signature, and OTel must carry this run's bearer token.
Nothing that arrives is written to disk or run.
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

from google.protobuf import json_format
from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)

MAX_BODY = 1024 * 1024
MAX_AGE_SECONDS = 300  # older signed webhooks are refused (Boat's own sample uses 300)
REMEMBERED = 1000  # event ids kept to drop repeats: delivery is at least once


@dataclass(frozen=True)
class LiveEvent:
    """A sandbox lifecycle event, from a webhook or an OTel log record."""

    id: str
    type: str  # sandbox.ready, .hydrated, .error, .archived, .degraded, .recovered
    sandbox_id: str
    sandbox_name: str = ""
    state: str = ""
    previous: str = ""
    reason: str = ""


@dataclass(frozen=True)
class Gauge:
    """The newest value of one metric, for one sandbox ("" for account-wide ones)."""

    sandbox_id: str
    name: str
    value: float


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


def decode(body: bytes, content_type: str, message):
    """OTLP/HTTP comes as protobuf or JSON; both fill the same message."""
    if "json" in content_type:
        return json_format.Parse(body, message, ignore_unknown_fields=True)
    message.ParseFromString(body)
    return message


def strings(attributes) -> dict[str, str]:
    return {a.key: a.value.string_value for a in attributes if a.value.HasField("string_value")}


def points(request: ExportMetricsServiceRequest):
    """(sandbox id, metric name, point) for every gauge point. Account metrics have no sandbox."""
    for resource in request.resource_metrics:
        owner = strings(resource.resource.attributes).get("boat.sandbox.id", "")
        metrics = (m for scope in resource.scope_metrics for m in scope.metrics)
        for metric in metrics:
            account = metric.name.startswith("boat.account.")
            for point in metric.gauge.data_points:
                sandbox = strings(point.attributes).get("boat.sandbox.id", owner)
                yield ("" if account else sandbox), metric.name, point


def read_metrics(body: bytes, content_type: str) -> list[Gauge]:
    """The newest point of every gauge, per sandbox."""
    newest: dict[tuple[str, str], tuple[int, float]] = {}
    for sandbox, name, point in points(decode(body, content_type, ExportMetricsServiceRequest())):
        value = point.as_double if point.HasField("as_double") else point.as_int
        if point.time_unix_nano >= newest.get((sandbox, name), (0, 0.0))[0]:
            newest[(sandbox, name)] = (point.time_unix_nano, float(value))
    return [Gauge(sandbox, name, value) for (sandbox, name), (_, value) in newest.items()]


def log_event(record) -> LiveEvent:
    a = strings(record.attributes)
    return LiveEvent(a.get("boat.event.id", ""), a.get("event.name") or record.event_name,
                     a.get("boat.sandbox.id", ""), a.get("boat.sandbox.name", ""),
                     a.get("boat.sandbox.state", ""), a.get("boat.sandbox.previous_state", ""),
                     a.get("boat.sandbox.reason", ""))


def read_logs(body: bytes, content_type: str) -> list[LiveEvent]:
    request = decode(body, content_type, ExportLogsServiceRequest())
    return [log_event(record) for resource in request.resource_logs
            for scope in resource.scope_logs for record in scope.log_records]


@dataclass(frozen=True)
class Listener:
    """Where received data goes. Both are called on the receiver's thread."""

    on_event: Callable[[LiveEvent], None]
    on_gauges: Callable[[list[Gauge]], None]


class Receiver:
    """An HTTP server on 127.0.0.1 for /webhook, /v1/logs, and /v1/metrics."""

    def __init__(self, listener: Listener, token: str, secret: str | None = None,
                 clock=time.time):
        self.listener = listener
        self.token, self.secret = token, secret  # secret arrives once the webhook exists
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
        self.listener.on_event(event)

    def handle(self, path: str, headers, body: bytes) -> int:
        """Check, read, and pass on one request. Returns the HTTP status."""
        routes = {"/webhook": self.webhook, "/v1/metrics": self.metrics, "/v1/logs": self.logs}
        route = routes.get(path)
        return route(headers, body) if route else 404

    def webhook(self, headers, body: bytes) -> int:
        if not (self.secret and signed(headers, body, self.secret, self.clock())):
            return 401
        self.event(webhook_event(body))
        return 200

    def has_token(self, headers) -> bool:
        return hmac.compare_digest(headers.get("Authorization") or "", f"Bearer {self.token}")

    def metrics(self, headers, body: bytes) -> int:
        if not self.has_token(headers):
            return 401
        self.listener.on_gauges(read_metrics(body, headers.get("Content-Type") or ""))
        return 200

    def logs(self, headers, body: bytes) -> int:
        if not self.has_token(headers):
            return 401
        for event in read_logs(body, headers.get("Content-Type") or ""):
            self.event(event)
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
                except (ValueError, KeyError, DecodeError, json_format.ParseError):
                    return 400

            def log_message(self, *args):  # keep the TUI's terminal clean
                pass

        return Handler
