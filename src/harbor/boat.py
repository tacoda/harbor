"""Harbor's one seam with Boat: sandboxes, and Boat conversations as agents.

Everything here turns Boat's SDK models into Harbor's small types (Box, Agent,
Line), so the app and its tests never touch the SDK.
"""

import base64
import shlex
import time
from collections.abc import Iterator
from dataclasses import replace

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import exec_command, stream_events
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.saved_snapshot_save_request import SavedSnapshotSaveRequest
from boat_sdk.models.ssh_key_request import SshKeyRequest
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest

from harbor.core import Agent, Artifact, Box, GitIdentity, Line, Order, Snapshot, SshTarget, Update

DEFAULT_URL = "https://boat.dev/api/v1"
EVENT_LIMIT = 50
READY_TIMEOUT_SECONDS = 600
CLONE_TIMEOUT_SECONDS = 600  # Boat's ceiling for one command
POLL_SECONDS = 2
STREAM_WINDOW_SECONDS = 60  # reconnect this often, so a reader can stop
# Boat answers conversation and command calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
HARBOR_MARK = "# harbor"  # first line of every command Harbor runs on a sandbox


def one_line(command: str) -> str:
    lines = command.strip().splitlines() or [""]
    return lines[0] + (" …" if len(lines) > 1 else "")


# The bases for a diff: upstream, else origin/HEAD, else HEAD.
BASE = """for base in '@{u}' origin/HEAD HEAD; do git -C "$d" rev-parse -q --verify "$base" >/dev/null && break; done"""
# Every repo in REPOS that has changes: commits not upstream, status, and the full diff.
# Read-only: it never touches the index.
DIFF_SCRIPT = r"""for d in REPOS; do
  [ -d "$d.git" ] || continue
  BASE
  status=$(git -C "$d" status --short)
  ahead=$(git -C "$d" log --oneline "$base"..HEAD)
  [ -z "$status$ahead" ] && continue
  echo "### ${d%/} (against $(git -C "$d" rev-parse --abbrev-ref "$base"))"
  [ -n "$ahead" ] && echo "$ahead"
  [ -n "$status" ] && echo "$status"
  git -C "$d" --no-pager diff "$base"
done""".replace("BASE", BASE)
# Tab-separated `kind<TAB>path` lines: changed repos and their changed files, then
# images from the last day under ~ and /tmp.
LIST_SCRIPT = r"""for d in ~/*/; do
  [ -d "$d.git" ] || continue
  BASE
  [ -z "$(git -C "$d" status --porcelain)$(git -C "$d" log --oneline "$base"..HEAD)" ] && continue
  printf 'diff	%s
' "${d%/}"
  { git -C "$d" diff --name-only --diff-filter=d "$base"; git -C "$d" ls-files --others --exclude-standard; } |
    while read -r f; do printf 'file	%s/%s
' "${d%/}" "$f"; done
done
find ~ /tmp -maxdepth 4 -type f \( -iname '*.png' -o -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.gif' \
  -o -iname '*.webp' \) -mmin -1440 -not -path '*/.git/*' -not -path '*/node_modules/*' 2>/dev/null |
  head -50 | while read -r f; do printf 'image	%s
' "$f"; done""".replace("BASE", BASE)
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]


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


TOOL_ARGS = ("command", "file_path", "path", "pattern", "url", "query")


def tool_text(tool: dict) -> str:
    """`Read /home/user/caml` for one tool call: its name and its main argument."""
    use = tool.get("use") or {}
    given = use.get("input") or {}
    args = [str(given[name]) for name in TOOL_ARGS if name in given]
    return " · ".join([use.get("name") or "tool", *args])[:160]


def prompt_line(data: dict) -> Line:
    if data.get("status") == "failed":
        return Line("error", f"{data.get('prompt', '')}\n✗ failed: {data.get('error')}")
    return Line("prompt", data.get("prompt", ""))


def to_line(event: SandboxEvent) -> Line:
    """One event as a transcript line. A response may be text, tool calls, or both."""
    data = event.data or {}
    if event.type == "prompt":
        return prompt_line(data)
    if event.type == "steer":
        return Line("steer", data.get("message", ""))
    if event.type != "response":
        return Line("info", event.type)
    parts = [data["content"]] if data.get("content") else []
    parts += [f"⚙ {tool_text(tool)}" for tool in data.get("tools") or []]
    return Line("response" if data.get("content") else "tool", "\n".join(parts) or "…")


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

    def create(self, name: str, snapshot: str | None = None) -> None:
        """A new sandbox, empty or started from a saved snapshot."""
        request = CreateSandboxRequest(name=name, var_from=snapshot or None)
        self.api.create(create_sandbox_request=request)

    # Snapshots

    def snapshots(self) -> list[Snapshot]:
        return [Snapshot(s.name, s.status, s.source_sandbox_id, s.size_bytes, s.error)
                for s in self.api.list_saved_snapshots().snapshots]

    def save_snapshot(self, sandbox_id: str, name: str) -> None:
        """Freeze the sandbox under this name. Boat finishes in the background."""
        request = SavedSnapshotSaveRequest(sandbox_id=sandbox_id, name=name)
        self.api.save_saved_snapshot(saved_snapshot_save_request=request)

    def delete_snapshot(self, name: str) -> None:
        self.api.delete_saved_snapshot(name)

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

    def artifacts(self, sandbox_id: str) -> list[Artifact]:
        """Changed repos and files, and recent images, found by one shell call."""
        listing = self._run(sandbox_id, LIST_SCRIPT, "Artifact search").stdout
        rows = [line.partition("\t")[::2] for line in listing.splitlines()]
        images = {path for kind, path in rows if kind == "image"}
        return [Artifact(kind, path.removeprefix("/home/user/"), path) for kind, path in rows
                if kind in ("diff", "file", "image") and path
                and not (kind == "file" and path in images)]  # an image is listed once

    def read_text(self, sandbox_id: str, path: str) -> str:
        return self.api.read_file(sandbox_id, path=path).content

    def download(self, sandbox_id: str, path: str) -> bytes:
        return bytes(self.api.artifact(sandbox_id, path=path))

    def commands(self, sandbox_id: str) -> str:
        """The commands Boat ran on the sandbox, newest last."""
        page = self.api.command_history(sandbox_id, mode="commands", limit=100)
        theirs = [c for c in reversed(page.commands) if not c.command.startswith(HARBOR_MARK)]
        return "\n".join(f"{c.started_at:%H:%M:%S}  exit {c.exit_code}  {one_line(c.command)}"
                         for c in theirs)

    def last_reply(self, sandbox_id: str, agent_id: str) -> str:
        """The agent's newest reply with text in it (tool-only turns have none)."""
        page = self.api.events(sandbox_id, limit=10, sort="desc", type="response",
                               conversation=agent_id)
        return next((e.data["content"] for e in page.events if (e.data or {}).get("content")), "")

    def new_agent(self, sandbox_id: str, order: Order) -> str | None:
        request = PromptRequest(
            provider=order.provider, model=order.model or None, prompt=order.task(), new=True)
        return self.api.prompt(sandbox_id, request).prompt_run.conversation_id

    def start_agent(self, order: Order) -> tuple[str, str | None]:
        """Start an agent: this task, on this repo, in this boat, with this provider and model.

        Starts the boat if it is stopped, sets the git identity, and clones the repo.
        Blocks until the agent starts. Returns the boat id and the agent's id.
        """
        if not order.boat:
            raise ValueError("An agent needs a boat. Create one first.")
        sandbox_id = self._ready(order)
        return sandbox_id, self.new_agent(sandbox_id, order)

    def find(self, ref: str) -> Sandbox:
        """A sandbox by id (`bx_...`) or by exact name."""
        if ref.startswith("bx_"):
            return self.api.get(ref).sandbox
        matches = [s for s in self.api.sandboxes(name=ref).sandboxes if s.name == ref]
        if len(matches) != 1:
            raise ValueError(f"{len(matches)} sandboxes are named {ref!r}. Use the id.")
        return matches[0]

    def _ready(self, order: Order) -> str:
        sandbox = self.find(order.boat)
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

    def _run(self, sandbox_id: str, script: str, what: str):
        """Run a shell command on the sandbox and return Boat's finished result."""
        script = f"{HARBOR_MARK}\n{script}"  # so the commands log can leave Harbor's own out
        answer = exec_command(self.api, sandbox_id, script, timeout_seconds=CLONE_TIMEOUT_SECONDS)
        result = answer.actual_instance  # a oneOf: finished (CommandResponse) or only started
        if not getattr(result, "success", False):
            raise RuntimeError(f"{what} failed: {getattr(result, 'stderr', '')[-300:]}")
        return result

    def _run_setup(self, sandbox_id: str, script: str) -> None:
        self._run(sandbox_id, script, "Setup")

    def diff(self, sandbox_id: str, repo: str | None = None) -> str:
        """What the agents changed in one repo (or every repo under ~), as git shows it."""
        repos = shlex.quote(repo.rstrip("/") + "/") if repo else "~/*/"
        result = self._run(sandbox_id, DIFF_SCRIPT.replace("REPOS", repos), "Diff")
        cut = "\n… (Boat cut the output short)" if result.stdout_truncated else ""
        return result.stdout + cut

    def prompt(self, sandbox_id: str, agent: Agent, text: str) -> None:
        request = PromptRequest(provider=agent.harness, prompt=text, conversation_id=agent.id)
        self.api.prompt(sandbox_id, request)

    def steer(self, sandbox_id: str, agent_id: str, text: str) -> None:
        self.api.steer(sandbox_id, SteerRequest(message=text), conversation=agent_id)

    def interrupt(self, sandbox_id: str, agent_id: str) -> None:
        self.api.interrupt(sandbox_id, conversation=agent_id)
