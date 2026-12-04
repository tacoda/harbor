"""The one seam between Harbor and the Boat API.

The app only calls this class. Tests replace it with a fake that has the same
methods, so no test touches the network.
"""

import os
import re
import time
from dataclasses import dataclass

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import wait_until_ready
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest

DEFAULT_URL = "https://boat.dev/api/v1"
EVENT_LIMIT = 50
SETUP_TIMEOUT_SECONDS = 600
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]
# owner/name only: the value goes into a shell script.
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def parse_repo(text: str) -> str:
    """Accept `owner/name` or a GitHub URL. Raise ValueError otherwise."""
    repo = re.sub(r"^(https://)?github\.com/", "", text.strip()).removesuffix(".git")
    if not REPO.match(repo):
        raise ValueError(f"Repo must look like owner/name, not {text!r}")
    return repo


@dataclass(frozen=True)
class Order:
    """One dispatch: a new sandbox, an optional repo, and the first task."""

    prompt: str
    provider: str
    model: str = ""
    repo: str = ""
    name: str = ""

    @property
    def folder(self) -> str:
        return "~/" + self.repo.split("/")[1]

    def setup_script(self) -> str | None:
        if not self.repo:
            return None
        url = f"https://github.com/{self.repo}.git"
        return f"gh repo clone {self.repo} {self.folder} || git clone {url} {self.folder}"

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

    def dispatch(self, order: Order) -> str | None:
        """Create a sandbox, clone the repo, and start the first agent. Blocks until started."""
        request = CreateSandboxRequest(name=order.name or None, setup_script=order.setup_script())
        sandbox_id = self.api.create(request).sandbox.id
        wait_until_ready(self.api, sandbox_id)
        if order.repo:
            self._wait_for_setup(sandbox_id)
        return self.new_agent(sandbox_id, order)

    def _wait_for_setup(self, sandbox_id: str) -> None:
        deadline = time.monotonic() + SETUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            sandbox = self.api.get(sandbox_id).sandbox
            if sandbox.setup_status == "failed":
                raise RuntimeError(f"Repo clone failed: {sandbox.setup_error}")
            if sandbox.setup_status in ("done", None):
                return
            time.sleep(2)
        raise TimeoutError(f"Repo clone still running after {SETUP_TIMEOUT_SECONDS}s")

    def prompt(self, sandbox_id: str, agent_id: str, text: str, provider: str | None) -> None:
        request = PromptRequest(provider=provider, prompt=text, conversation_id=agent_id)
        self.api.prompt(sandbox_id, request)

    def steer(self, sandbox_id: str, agent_id: str, text: str) -> None:
        self.api.steer(sandbox_id, SteerRequest(message=text), conversation=agent_id)

    def interrupt(self, sandbox_id: str, agent_id: str) -> None:
        self.api.interrupt(sandbox_id, conversation=agent_id)
