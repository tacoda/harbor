import hashlib
import hmac
import json
import urllib.error
import urllib.request

import pytest
from google.protobuf import json_format
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import (
    ExportMetricsServiceRequest,
)

from harbor.live import (
    Gauge,
    Listener,
    LiveEvent,
    Receiver,
    read_logs,
    read_metrics,
    signed,
    webhook_event,
)

SECRET = "whsec_test"
NOW = 1_800_000_000
EVENT = {"id": "evt_1", "type": "sandbox.degraded", "createdAt": "2026-12-04T12:00:00Z",
         "data": {"sandbox": {"id": "bx_1", "name": "agent-fix"}, "previousState": "ready",
                  "state": "ready", "reason": "disk 95% full"}}
DEGRADED = LiveEvent("evt_1", "sandbox.degraded", "bx_1", "agent-fix", "ready", "ready",
                     "disk 95% full")


def sign(body: bytes, delivery="evt_1", timestamp=NOW, secret=SECRET) -> dict[str, str]:
    digest = hmac.new(secret.encode(), f"{delivery}.{timestamp}.".encode() + body,
                      hashlib.sha256).hexdigest()
    return {"X-Ascii-Delivery": delivery, "X-Ascii-Timestamp": str(timestamp),
            "X-Ascii-Signature": f"v1={digest}"}


def test_a_webhook_signed_with_the_secret_passes():
    body = json.dumps(EVENT).encode()
    assert signed(sign(body), body, SECRET, now=NOW + 10)


@pytest.mark.parametrize("change", [
    lambda h, b: (h, b + b" "),                                       # body changed
    lambda h, b: ({**h, "X-Ascii-Signature": "v1=" + "0" * 64}, b),  # wrong signature
    lambda h, b: (sign(b, secret="whsec_other"), b),                 # another secret
    lambda h, b: (sign(b, timestamp=NOW - 301), b),                  # too old to trust
    lambda h, b: ({k: v for k, v in h.items() if k != "X-Ascii-Signature"}, b),
    lambda h, b: ({**h, "X-Ascii-Timestamp": "soon"}, b),
])
def test_a_webhook_that_does_not_check_out_fails(change):
    body = json.dumps(EVENT).encode()
    headers, body = change(sign(body), body)
    assert not signed(headers, body, SECRET, now=NOW)


def test_a_webhook_body_becomes_a_live_event():
    assert webhook_event(json.dumps(EVENT).encode()) == DEGRADED


def metrics_request() -> ExportMetricsServiceRequest:
    return json_format.ParseDict({"resourceMetrics": [{
        "resource": {"attributes": [
            {"key": "boat.sandbox.id", "value": {"stringValue": "bx_1"}}]},
        "scopeMetrics": [{"metrics": [
            {"name": "boat.sandbox.cpu.utilization", "unit": "1", "gauge": {"dataPoints": [
                {"asDouble": 0.25, "timeUnixNano": "1", "attributes": [
                    {"key": "boat.sandbox.id", "value": {"stringValue": "bx_1"}}]},
                {"asDouble": 0.5, "timeUnixNano": "2", "attributes": [
                    {"key": "boat.sandbox.id", "value": {"stringValue": "bx_1"}}]}]}},
            {"name": "boat.account.sandboxes.active", "gauge": {"dataPoints": [
                {"asInt": "3", "timeUnixNano": "2"}]}}]}]}]},
        ExportMetricsServiceRequest())


@pytest.mark.parametrize("content_type, encode", [
    ("application/x-protobuf", lambda m: m.SerializeToString()),
    ("application/json", lambda m: json_format.MessageToJson(m).encode()),
])
def test_metrics_read_from_protobuf_or_json_keep_the_newest_point(content_type, encode):
    gauges = read_metrics(encode(metrics_request()), content_type)
    assert Gauge("bx_1", "boat.sandbox.cpu.utilization", 0.5) in gauges
    assert Gauge("", "boat.account.sandboxes.active", 3.0) in gauges
    assert len(gauges) == 2


def test_lifecycle_logs_become_live_events():
    attributes = {"boat.event.id": "evt_1", "event.name": "sandbox.degraded",
                  "boat.sandbox.id": "bx_1", "boat.sandbox.name": "agent-fix",
                  "boat.sandbox.state": "ready", "boat.sandbox.previous_state": "ready",
                  "boat.sandbox.reason": "disk 95% full"}
    request = json_format.ParseDict({"resourceLogs": [{"scopeLogs": [{"logRecords": [{
        "attributes": [{"key": k, "value": {"stringValue": v}} for k, v in attributes.items()],
    }]}]}]}, ExportLogsServiceRequest())
    assert read_logs(request.SerializeToString(), "application/x-protobuf") == [DEGRADED]


# The receiver: a real HTTP server on 127.0.0.1


@pytest.fixture
def receiver():
    got = []
    server = Receiver(Listener(got.append, got.extend), token="t0k", secret=SECRET,
                      clock=lambda: NOW)
    server.start()
    yield server, got
    server.stop()


def post(server, path, body, headers):
    request = urllib.request.Request(f"http://127.0.0.1:{server.port}{path}", data=body,
                                     headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status
    except urllib.error.HTTPError as error:
        return error.code


def test_the_receiver_takes_a_signed_webhook_and_refuses_an_unsigned_one(receiver):
    server, got = receiver
    body = json.dumps(EVENT).encode()
    assert post(server, "/webhook", body, sign(body)) == 200
    assert post(server, "/webhook", body, {}) == 401
    assert got == [DEGRADED]


def test_the_receiver_wants_the_token_for_otel(receiver):
    server, got = receiver
    body = metrics_request().SerializeToString()
    protobuf = {"Content-Type": "application/x-protobuf"}
    assert post(server, "/v1/metrics", body, protobuf) == 401
    assert post(server, "/v1/metrics", body, {**protobuf, "Authorization": "Bearer nope"}) == 401
    assert post(server, "/v1/metrics", body, {**protobuf, "Authorization": "Bearer t0k"}) == 200
    assert len(got) == 2


def test_the_receiver_refuses_big_bodies_unknown_paths_and_garbage(receiver):
    server, got = receiver
    auth = {"Authorization": "Bearer t0k", "Content-Type": "application/x-protobuf"}
    assert post(server, "/v1/metrics", b"x" * (2 * 1024 * 1024), auth) == 413
    assert post(server, "/admin", b"{}", auth) == 404
    assert post(server, "/v1/logs", b"\xff\xfe not protobuf", auth) == 400
    assert got == []
