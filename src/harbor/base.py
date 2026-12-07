"""Build the base image: a fresh sandbox, the config's script, then a snapshot.

`harbor base` (or the TUI's rebuild command) makes the sandbox, lets Boat run the
script in the background, saves the sandbox as the snapshot named in the config
("base" by default) once the script is done, and deletes the sandbox. Saving under
a taken name replaces that snapshot once the new one is ready, so the base image
stays exactly one. Every new agent then starts from it, tools already installed.
"""

import time
from pathlib import Path

from harbor.boat import Boat
from harbor.config import CONFIG_PATH, Settings
from harbor.core import Snapshot

SETUP_WAIT_SECONDS = 1800  # the script installs everything; Boat runs it in the background


class BaseBuild:
    """One rebuild, step by step, so the CLI can stream it and the TUI can notify."""

    def __init__(self, boat: Boat, settings: Settings):
        self.boat = boat
        self.settings = settings
        self.sandbox_id = ""

    @property
    def name(self) -> str:
        """The snapshot this build replaces: the config's `snapshot`, or "base"."""
        return self.settings.snapshot or "base"

    def script(self) -> str:
        """The config's base script, read now. Missing file or key is an error."""
        if not self.settings.base:
            raise ValueError('Add base = "path/to/base.sh" to the config to build a base image')
        path = Path(self.settings.base).expanduser()
        if not path.is_file():
            raise ValueError(f"{path}: no such script (base in {CONFIG_PATH} names it)")
        return path.read_text()

    def run(self, say=lambda text: None) -> Snapshot:
        """Build the image: sandbox, script, snapshot. `say` reports each step."""
        name, script = self.name, self.script()
        say(f"Creating a sandbox to build {name}…")
        self.sandbox_id = self.boat.build_box(script, self.settings.auto_stop_seconds)
        say("Sandbox is up. The script is running; this is the slow part.")
        self.wait_setup(say)
        self.check_credentials(say)
        say(f"Script done. Saving the sandbox as {name}; Boat builds it in the background.")
        self.boat.save_snapshot(self.sandbox_id, name)
        snapshot = self.boat.wait_snapshot(name)
        if snapshot.status != "ready":
            raise RuntimeError(f"{name} failed: {snapshot.error}")
        self.boat.delete(self.sandbox_id)
        say(f"{name} is ready. New agents start from it.")
        return snapshot

    def wait_setup(self, say) -> None:
        """Wait for Boat's setup to finish. A failure stops the build, sandbox kept."""
        deadline = time.monotonic() + SETUP_WAIT_SECONDS
        while True:
            status, error = self.boat.setup_state(self.sandbox_id)
            if status == "done":
                return
            if status == "failed":
                raise RuntimeError(f"The base script failed: {error[-300:]}")
            if time.monotonic() >= deadline:
                raise TimeoutError(f"The base script ran over {SETUP_WAIT_SECONDS // 60} minutes")
            time.sleep(5)

    def check_credentials(self, say) -> None:
        """Refuse to bake credentials into the image.

        A snapshot keeps everything on the disk, so a token file saved here would ride
        along in every agent's sandbox. Credentials belong in env variables, which Harbor
        forwards onto each sandbox at start; the image itself stays clean."""
        found = self.boat.credential_files(self.sandbox_id)
        if found:
            raise RuntimeError(
                "The base script put credential files on the disk: "
                f"{', '.join(found)}. Delete them or read them from env variables instead; "
                "Harbor forwards the config's env vars onto every sandbox, and a snapshot "
                "copies the whole disk.")