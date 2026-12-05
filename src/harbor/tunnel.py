"""A cloudflared quick tunnel: a public HTTPS URL for Harbor's local receiver.

The URL is new on every run and lives only while Harbor does. cloudflared prints
it to stderr, so a thread reads stderr for the URL and then keeps reading, which
stops a full pipe from blocking cloudflared.
"""

import queue
import re
import subprocess
import threading
import time

URL = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


class Tunnel:
    def __init__(self, port: int, command: list[str] | None = None):
        self.port = port
        self.command = command or ["cloudflared"]
        self.process: subprocess.Popen | None = None
        self.lines: queue.Queue[str] = queue.Queue()

    def start(self, timeout: float = 30) -> str:
        """Start cloudflared and return its public URL."""
        argv = [*self.command, "tunnel", "--no-autoupdate", "--url",
                f"http://127.0.0.1:{self.port}"]
        try:
            self.process = subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.PIPE, text=True)
        except FileNotFoundError as error:
            raise RuntimeError("Live events need cloudflared: brew install cloudflared") from error
        threading.Thread(target=self._read, daemon=True).start()
        try:
            return self._url(time.monotonic() + timeout)
        except TimeoutError:
            self.stop()
            raise

    def _read(self) -> None:
        for line in self.process.stderr:
            self.lines.put(line)

    def _url(self, deadline: float) -> str:
        while (left := deadline - time.monotonic()) > 0:
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                break
            if found := URL.search(line):
                return found.group(0)
        raise TimeoutError("cloudflared did not report a tunnel URL")

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
