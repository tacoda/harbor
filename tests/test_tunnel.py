import sys

import pytest

from harbor.tunnel import Tunnel


def fake_cloudflared(script: str) -> list[str]:
    """A stand-in for cloudflared: Python running this script, ignoring the tunnel flags."""
    return [sys.executable, "-c", script]


def test_the_tunnel_reports_its_public_url():
    tunnel = Tunnel(8123, fake_cloudflared(
        "import sys, time\n"
        "print('INF Requesting new quick Tunnel', file=sys.stderr, flush=True)\n"
        "print('INF |  https://calm-otter-12.trycloudflare.com  |', file=sys.stderr, flush=True)\n"
        "time.sleep(30)"))
    try:
        assert tunnel.start(timeout=10) == "https://calm-otter-12.trycloudflare.com"
    finally:
        tunnel.stop()
    assert tunnel.process.poll() is not None


def test_a_tunnel_that_never_says_its_url_times_out_and_stops():
    tunnel = Tunnel(8123, fake_cloudflared("import time; time.sleep(30)"))
    with pytest.raises(TimeoutError):
        tunnel.start(timeout=0.5)
    assert tunnel.process.poll() is not None


def test_without_cloudflared_the_error_says_how_to_get_it():
    with pytest.raises(RuntimeError, match="brew install cloudflared"):
        Tunnel(8123, ["/nonexistent/cloudflared"]).start(timeout=1)
