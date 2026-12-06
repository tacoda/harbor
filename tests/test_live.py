import hashlib
import hmac
import json
import urllib.error
import urllib.request

import pytest

from harbor.live import (
    LiveEvent,
    Receiver,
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


# The receiver: a real HTTP server on 127.0.0.1


@pytest.fixture
def receiver():
    got = []
    server = Receiver(got.append, secret=SECRET, clock=lambda: NOW)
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


def test_the_receiver_passes_on_each_event_once(receiver):
    server, got = receiver
    body = json.dumps(EVENT).encode()
    assert post(server, "/webhook", body, sign(body)) == 200
    assert post(server, "/webhook", body, sign(body)) == 200  # Boat redelivers
    assert got == [DEGRADED]


def test_the_receiver_refuses_big_bodies_unknown_paths_and_garbage(receiver):
    server, got = receiver
    garbage = b"\xff\xfe not json"
    assert post(server, "/webhook", b"x" * (2 * 1024 * 1024), {}) == 413
    assert post(server, "/admin", b"{}", {}) == 404
    assert post(server, "/webhook", garbage, sign(garbage)) == 400
    assert got == []
