"""The one seam between Harbor and the Boat API.

The app only calls this class. Tests replace it with a fake that has the same
methods, so no test touches the network.
"""

import base64
import os
import re
import time
from dataclasses import dataclass, field

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import exec_command
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.create_sandbox_request_files_inner import CreateSandboxRequestFilesInner
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest

DEFAULT_URL = "https://boat.dev/api/v1"
EVENT_LIMIT = 50
SETUP_TIMEOUT_SECONDS = 600
READY_TIMEOUT_SECONDS = 600
CLONE_TIMEOUT_SECONDS = 600  # Boat's ceiling for one command
POLL_SECONDS = 2
# Boat answers conversation and command calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]
# owner/name only: the value goes into a shell script.
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def parse_repo(text: str) -> str:
    """Accept `owner/name` or a GitHub URL. Raise ValueError otherwise."""
    repo = re.sub(r"^(https://)?github\.com/", "", text.strip()).removesuffix(".git")
    if not REPO.match(repo):
        raise ValueError(f"Repo must look like owner/name, not {text!r}")
    return repo


def file_entry(path: str, data: bytes) -> CreateSandboxRequestFilesInner:
    try:
        return CreateSandboxRequestFilesInner(path=path, content=data.decode("utf-8"))
    except UnicodeDecodeError:
        content = base64.b64encode(data).decode("ascii")
        return CreateSandboxRequestFilesInner(path=path, content=content, encoding="base64")


@dataclass(frozen=True)
class Order:
    """One dispatch: a new sandbox, an optional repo, and the first task."""

    prompt: str
    provider: str
    model: str = ""
    repo: str = ""
    sandbox: str = ""  # existing sandbox id or name; blank creates a new one
    name: str = ""
    snapshot: str = ""  # saved snapshot name, id, or share code to start from
    env: dict[str, str] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)  # sandbox path -> contents

    def create_request(self) -> CreateSandboxRequest:
        return CreateSandboxRequest(
            name=self.name or None,
            setup_script=self.setup_script(),
            var_from=self.snapshot or None,
            env=self.env or None,
            files=[file_entry(path, data) for path, data in self.files.items()] or None,
        )

    @property
    def folder(self) -> str:
        return "~/" + self.repo.split("/")[1]

    def clone_command(self) -> str:
        """Clone once. A second dispatch to the same sandbox reuses the folder."""
        url = f"https://github.com/{self.repo}.git"
        return (f"[ -d {self.folder} ] || gh repo clone {self.repo} {self.folder}"
                f" || git clone {url} {self.folder}")

    def setup_script(self) -> str | None:
        return self.clone_command() if self.repo else None

    def task(self) -> str:
        if not self.repo:
            return self.prompt
        return f"The repository {self.repo} is cloned at {self.folder}. Work there.\n\n{self.prompt}"


class Boat:
    def __init__(self, api: BoatApi):
        self.api = api

    @classmethod
    def from_env(cls) -> "Boat":
        key = os.environ.get("BOAT_API_KEY")
        if not key:
            raise SystemExit("Set BOAT_API_KEY. Create one at https://boat.dev/dashboard?tab=api-keys")
        config = Configuration(host=os.getenv("BOAT_BASE_URL", DEFAULT_URL), access_token=key)
        return cls(BoatApi(ApiClient(config)))

    # Sandboxes

    def sandboxes(self) -> list[Sandbox]:
        return self.api.sandboxes().sandboxes

    def create(self, name: str) -> Sandbox:
        return self.api.create(CreateSandboxRequest(name=name)).sandbox

    def stop(self, sandbox_id: str) -> None:
        self.api.stop(sandbox_id)

    def resume(self, sandbox_id: str) -> None:
        self.api.resume(sandbox_id)

    def fork(self, sandbox_id: str) -> None:
        self.api.fork(sandbox_id)

    def rename(self, sandbox_id: str, name: str) -> None:
        self.api.update(sandbox_id, UpdateSandboxRequest(name=name))

    def delete(self, sandbox_id: str) -> None:
        # Boat refuses the delete unless this header repeats the id.
        self.api.delete_sandbox(x_ascii_confirm_delete=sandbox_id, sandbox_id=sandbox_id)

    def desktop_url(self, sandbox_id: str) -> str | None:
        return self.api.desktop(sandbox_id).desktop_url

    # Agents (Boat conversations)

    def agents(self, sandbox_id: str) -> list[Conversation]:
        return self.api.conversations(sandbox_id).conversations

    def events(self, sandbox_id: str, agent_id: str) -> list[SandboxEvent]:
        page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="desc", conversation=agent_id)
        return list(reversed(page.events))

    def new_agent(self, sandbox_id: str, order: Order) -> str | None:
        request = PromptRequest(
            provider=order.provider, model=order.model or None, prompt=order.task(), new=True)
        return self.api.prompt(sandbox_id, request).prompt_run.conversation_id

    def dispatch(self, order: Order) -> tuple[str, str | None]:
        """Do this task, on this repo, in this sandbox, with this provider and model.

        Uses the named sandbox (resuming it if stopped) or creates one. Blocks until
        the agent starts. Returns the sandbox id and the agent's conversation id.
        """
        sandbox_id = self._into_existing(order) if order.sandbox else self._into_new(order)
        return sandbox_id, self.new_agent(sandbox_id, order)

    def find(self, ref: str) -> Sandbox:
        """A sandbox by id (`bx_...`) or by exact name."""
        if ref.startswith("bx_"):
            return self.api.get(ref).sandbox
        matches = [s for s in self.api.sandboxes(name=ref).sandboxes if s.name == ref]
        if len(matches) != 1:
            raise ValueError(f"{len(matches)} sandboxes are named {ref!r}. Use the id.")
        return matches[0]

    def _into_new(self, order: Order) -> str:
        sandbox_id = self.api.create(order.create_request()).sandbox.id
        self._wait_live(sandbox_id)
        if order.repo:
            self._wait_for_setup(sandbox_id)
        return sandbox_id

    def _into_existing(self, order: Order) -> str:
        sandbox = self.find(order.sandbox)
        if sandbox.state not in LIVE:
            self.api.resume(sandbox.id)
        self._wait_live(sandbox.id)
        if order.repo:
            self._clone(sandbox.id, order)
        return sandbox.id

    def _wait_live(self, sandbox_id: str) -> None:
        deadline = time.monotonic() + READY_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            sandbox = self.api.get(sandbox_id).sandbox
            if sandbox.state in LIVE:
                return
            if sandbox.state in ("error", "cancelled"):
                raise RuntimeError(f"Sandbox {sandbox_id} is {sandbox.state}: {sandbox.error}")
            time.sleep(POLL_SECONDS)
        raise TimeoutError(f"Sandbox {sandbox_id} not ready after {READY_TIMEOUT_SECONDS}s")

    def _clone(self, sandbox_id: str, order: Order) -> None:
        result = exec_command(self.api, sandbox_id, order.clone_command(),
                              timeout_seconds=CLONE_TIMEOUT_SECONDS)
        if not result.success:
            raise RuntimeError(f"Repo clone failed: {result.stderr[-300:]}")

    def _wait_for_setup(self, sandbox_id: str) -> None:
        deadline = time.monotonic() + SETUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            sandbox = self.api.get(sandbox_id).sandbox
            if sandbox.setup_status == "failed":
                raise RuntimeError(f"Repo clone failed: {sandbox.setup_error}")
            if sandbox.setup_status in ("done", None):
                return
            time.sleep(POLL_SECONDS)
        raise TimeoutError(f"Repo clone still running after {SETUP_TIMEOUT_SECONDS}s")

    def prompt(self, sandbox_id: str, agent_id: str, text: str, provider: str | None) -> None:
        request = PromptRequest(provider=provider, prompt=text, conversation_id=agent_id)
        self.api.prompt(sandbox_id, request)

    def steer(self, sandbox_id: str, agent_id: str, text: str) -> None:
        self.api.steer(sandbox_id, SteerRequest(message=text), conversation=agent_id)

    def interrupt(self, sandbox_id: str, agent_id: str) -> None:
        self.api.interrupt(sandbox_id, conversation=agent_id)
