"""Harbor's one seam with Boat: sandboxes, and Boat conversations as agents.

Everything here turns Boat's SDK models into Harbor's small types (Box, Agent,
Line), so the app and its tests never touch the SDK.
"""

import base64
import time
from collections.abc import Iterator
from dataclasses import replace

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import exec_command, stream_events
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.create_sandbox_request_files_inner import CreateSandboxRequestFilesInner
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.ssh_key_request import SshKeyRequest
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest

from harbor.core import Agent, Box, GitIdentity, Line, Order, SshTarget, Update

DEFAULT_URL = "https://boat.dev/api/v1"
EVENT_LIMIT = 50
SETUP_TIMEOUT_SECONDS = 600
READY_TIMEOUT_SECONDS = 600
CLONE_TIMEOUT_SECONDS = 600  # Boat's ceiling for one command
POLL_SECONDS = 2
STREAM_WINDOW_SECONDS = 60  # reconnect this often, so a reader can stop
# Boat answers conversation and command calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]


def file_entry(path: str, data: bytes) -> CreateSandboxRequestFilesInner:
    try:
        return CreateSandboxRequestFilesInner(path=path, content=data.decode("utf-8"))
    except UnicodeDecodeError:
        content = base64.b64encode(data).decode("ascii")
        return CreateSandboxRequestFilesInner(path=path, content=content, encoding="base64")


def create_request(order: Order, identity: GitIdentity | None = None) -> CreateSandboxRequest:
    return CreateSandboxRequest(
        name=order.name or None,
        setup_script=order.prepare_command(identity),
        var_from=order.snapshot or None,
        env=order.env or None,
        files=[file_entry(path, data) for path, data in order.files.items()] or None,
    )


def issue(s: Sandbox) -> str | None:
    """The first thing about a sandbox that needs a person, if any."""
    problems = [
        (s.state in ("error", "cancelled"), f"{s.state}: {s.error}"),
        (s.health == "degraded", f"degraded: {s.health_reason}"),
        (s.setup_status == "failed", f"setup failed: {s.setup_error}"),
    ]
    return next((text for found, text in problems if found), None)


def to_box(s: Sandbox) -> Box:
    details = (("sandbox", s.name), ("id", s.id), ("state", s.state), ("type", s.type),
               ("environment", s.environment), ("auto-stop", s.archive_after),
               ("desktop", s.desktop_available), ("error", s.error))
    return Box(id=s.id, name=s.name, state=s.state, live=s.state in LIVE, details=details,
               issue=issue(s), cost=s.cost.dollars if s.cost else None, stops_at=s.archive_after)


def to_agent(c: Conversation) -> Agent:
    return Agent(id=c.id, harness=c.last_harness, model=c.last_model, running=c.running,
                 preview=c.last_prompt_preview or "", prompts=c.prompts,
                 last_active=c.last_prompt_at)


def to_line(event: SandboxEvent) -> Line:
    data = event.data or {}
    if event.type == "prompt":
        return Line("prompt", data.get("prompt", ""))
    if event.type == "steer":
        return Line("steer", data.get("message", ""))
    if event.type == "response" and data.get("content"):
        return Line("response", data["content"])
    return Line("info", event.type)


def event_cursor(event: SandboxEvent) -> str | None:
    """Where the live stream picks up after this event (Boat's cursor format)."""
    if event.timestamp is None or event.id is None:
        return None
    raw = f"{event.timestamp}:{event.id}".encode()
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def frame_update(frame: dict) -> Update | None:
    """A stream frame as a transcript update. Text deltas grow their message."""
    if frame.get("type") == "text_delta":
        text = Line("response", frame.get("text") or "")
        return Update(f"msg:{frame.get('messageId')}", text, append=True)
    if frame.get("type") != "event":
        return None
    line = to_line(SandboxEvent.from_dict(frame["event"]))
    if line.kind == "response" and frame.get("streamedMessageIds"):
        return None  # its text already arrived as deltas
    return Update(f"ev:{frame['event'].get('id')}", line)


class Queued:
    """Boat sends a prompt twice: queued (id `qp-...`), then with its real id.

    This drops the queued line when the real one arrives, so each prompt shows once.
    """

    def __init__(self):
        self.keys: dict[str, str] = {}  # prompt text -> key of its queued line

    def __call__(self, update: Update | None) -> Update | None:
        if not (update and update.line.kind == "prompt"):
            return update
        if update.key.startswith("ev:qp-"):
            self.keys[update.line.text] = update.key
            return update
        queued = self.keys.pop(update.line.text, None)
        return replace(update, drop=(queued,)) if queued else update


class Boat:
    providers = PROVIDERS

    def __init__(self, api: BoatApi, identity: GitIdentity | None = None):
        self.api = api
        self.identity = identity  # set on every sandbox before an agent starts

    @classmethod
    def connect(cls, token: str, base_url: str | None,
                identity: GitIdentity | None = None) -> "Boat":
        config = Configuration(host=base_url or DEFAULT_URL, access_token=token)
        return cls(BoatApi(ApiClient(config)), identity)

    def check(self, order: Order) -> None:
        PromptRequest(provider=order.provider, prompt="check")  # rejects an unknown provider

    # Sandboxes

    def boxes(self) -> list[Box]:
        return [to_box(s) for s in self.api.sandboxes().sandboxes]

    def create(self, name: str) -> None:
        self.api.create(create_sandbox_request=CreateSandboxRequest(name=name))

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

    def ssh(self, sandbox_id: str, public_key: str) -> SshTarget:
        """Authorize the key on the sandbox and say where to connect."""
        answer = self.api.ssh_key(sandbox_id, SshKeyRequest(key=public_key))
        host, _, port = (answer.ssh_endpoint or f"{answer.machine_ip}:22").rpartition(":")
        return SshTarget(host=host, port=int(port), user=answer.ssh_user or "user",
                         host_key=answer.host_key)

    # Agents (Boat conversations)

    def agents(self, sandbox_id: str) -> list[Agent]:
        return [to_agent(c) for c in self.api.conversations(sandbox_id).conversations]

    def events(self, sandbox_id: str, agent_id: str) -> list[Line]:
        page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="desc", conversation=agent_id)
        return [to_line(e) for e in reversed(page.events)]

    def stream(self, sandbox_id: str, agent_id: str) -> Iterator[Update | None]:
        page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="desc", conversation=agent_id)
        past, once = list(reversed(page.events)), Queued()
        for event in past:
            yield once(Update(f"ev:{event.id}", to_line(event)))
        cursor = event_cursor(past[-1]) if past else None
        while True:
            try:
                for frame in stream_events(self.api, sandbox_id, conversation=agent_id,
                                           cursor=cursor, timeout_seconds=STREAM_WINDOW_SECONDS):
                    cursor = frame.get("cursor") or cursor
                    yield once(frame_update(frame))
            except TimeoutError:
                pass
            yield None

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
        request = create_request(order, self.identity)
        sandbox_id = self.api.create(create_sandbox_request=request).sandbox.id
        self._wait_live(sandbox_id)
        if request.setup_script:
            self._wait_for_setup(sandbox_id)
        return sandbox_id

    def _into_existing(self, order: Order) -> str:
        sandbox = self.find(order.sandbox)
        if sandbox.state not in LIVE:
            self.api.resume(sandbox.id)
        self._wait_live(sandbox.id)
        script = order.prepare_command(self.identity)
        if script:
            self._run_setup(sandbox.id, script)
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

    def _run_setup(self, sandbox_id: str, script: str) -> None:
        answer = exec_command(self.api, sandbox_id, script, timeout_seconds=CLONE_TIMEOUT_SECONDS)
        result = answer.actual_instance  # a oneOf: finished (CommandResponse) or only started
        if not getattr(result, "success", False):
            raise RuntimeError(f"Setup failed: {getattr(result, 'stderr', '')[-300:]}")

    def _wait_for_setup(self, sandbox_id: str) -> None:
        deadline = time.monotonic() + SETUP_TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            sandbox = self.api.get(sandbox_id).sandbox
            if sandbox.setup_status == "failed":
                raise RuntimeError(f"Setup failed: {sandbox.setup_error}")
            if sandbox.setup_status in ("done", None):
                return
            time.sleep(POLL_SECONDS)
        raise TimeoutError(f"Setup still running after {SETUP_TIMEOUT_SECONDS}s")

    def prompt(self, sandbox_id: str, agent: Agent, text: str) -> None:
        request = PromptRequest(provider=agent.harness, prompt=text, conversation_id=agent.id)
        self.api.prompt(sandbox_id, request)

    def steer(self, sandbox_id: str, agent_id: str, text: str) -> None:
        self.api.steer(sandbox_id, SteerRequest(message=text), conversation=agent_id)

    def interrupt(self, sandbox_id: str, agent_id: str) -> None:
        self.api.interrupt(sandbox_id, conversation=agent_id)
