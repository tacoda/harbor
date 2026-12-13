"""Harbor's one seam with Boat: sandboxes, and Boat conversations as agents.

Everything here turns Boat's SDK models into Harbor's small types (Box, Agent,
Line), so the app and its tests never touch the SDK.
"""

import json
import re
import shlex
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import exec_command, stream_events
from boat_sdk.models.command_request import CommandRequest
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.host_port_request import HostPortRequest
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.saved_snapshot import SavedSnapshot
from boat_sdk.models.saved_snapshot_save_request import SavedSnapshotSaveRequest
from boat_sdk.models.ssh_key_request import SshKeyRequest
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest
from boat_sdk.models.webhook_create_request import WebhookCreateRequest
from boat_sdk.models.webhook_event_type import WebhookEventType

from harbor.core import (
    Agent,
    Artifact,
    Box,
    GitIdentity,
    Line,
    Order,
    Result,
    Snapshot,
    SshTarget,
)

DEFAULT_URL = "https://boat.dev/api/v1"
EVENT_LIMIT = 200  # Boat's most per page
MAX_EVENTS = 5000  # a whole session, but a bounded one
RESULT_LINES = 12  # tool output lines shown per call
RESULT_WIDTH = 300  # characters per output line
READY_TIMEOUT_SECONDS = 600
CLONE_TIMEOUT_SECONDS = 600  # Boat's ceiling for one command
POLL_SECONDS = 2
SNAPSHOT_POLL_SECONDS = 10
SNAPSHOT_TIMEOUT_SECONDS = 1200  # a running sandbox takes a fresh capture first
SETUP_TIMEOUT_SECONDS = 1800  # the base script installs everything; Boat runs it in the background
# Boat answers conversation and command calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
HARBOR_MARK = "# harbor"  # first line of every command Harbor runs on a sandbox
LIVE_WEBHOOK = "harbor-live"  # the webhook Harbor registers for its tunnel


@dataclass(frozen=True)
class LiveLink:
    """What connect_live registered, so disconnect_live can remove exactly that."""

    webhook_id: str
    secret: str  # the webhook's signing secret; Boat shows it only once


def one_line(command: str) -> str:
    lines = command.strip().splitlines() or [""]
    return lines[0] + (" …" if len(lines) > 1 else "")


# The diff bases for a repo: upstream, else origin/HEAD, else HEAD. Not the base image:
# that constant is BASE in harbor.base, which is why this one is spelled out.
DIFF_BASE = """for base in '@{u}' origin/HEAD HEAD; do git -C "$d" rev-parse -q --verify "$base" >/dev/null && break; done"""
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
done""".replace("BASE", DIFF_BASE)
DOCUMENT_EXTS = ("pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "rtf", "epub",
                 "pages", "numbers", "key", "csv", "md", "markdown", "txt", "json",
                 "yaml", "yml", "toml", "html")
DOCUMENT_FIND = " -o ".join(f"-iname '*.{ext}'" for ext in DOCUMENT_EXTS)
# Tab-separated `kind<TAB>path` lines: changed repos and their changed files, then
# images and documents from the last day under ~ and /tmp.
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
' "$f"; done
find ~ /tmp -maxdepth 4 -type f \( DOCS \) -mmin -1440 -not -path '*/.git/*' \
  -not -path '*/node_modules/*' -not -path '*/.*' 2>/dev/null |
  head -50 | while read -r f; do printf 'document	%s
' "$f"; done""".replace("BASE", DIFF_BASE).replace("DOCS", DOCUMENT_FIND)
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]


def issue(s: Sandbox) -> str | None:
    """The first thing about a sandbox that needs a person, if any."""
    problems = [
        (s.state in ("error", "cancelled"), f"{s.state}: {s.error}"),
        (s.health == "degraded", f"degraded: {s.health_reason}"),
        (s.setup_status == "failed", f"setup failed: {s.setup_error}"),
        (ERROR_LABEL in (s.labels or {}), (s.labels or {}).get(ERROR_LABEL)),
    ]
    return next((text for found, text in problems if found), None)


AGENT_LABEL = "harbor/agent"  # the agent's conversation id, once it has started
ERROR_LABEL = "harbor/error"  # why the start failed, so the row shows why instead of "no agent"


def agent_labels(order: Order, agent_id: str | None = None) -> dict[str, str]:
    """What a sandbox remembers about its agent, so a stopped one still shows its task."""
    labels = {"harbor/harness": order.provider, "harbor/model": order.model,
              "harbor/repo": order.repo, "harbor/task": order.prompt.splitlines()[0][:200],
              "harbor/snapshot": order.snapshot}
    if agent_id:
        labels[AGENT_LABEL] = agent_id
    return {key: value for key, value in labels.items() if value}


def agent_from_labels(labels: dict[str, str]) -> Agent | None:
    if AGENT_LABEL not in labels:
        return None
    return Agent(labels[AGENT_LABEL], labels.get("harbor/harness"),
                 labels.get("harbor/model") or None, running=False,
                 preview=labels.get("harbor/task", ""))


def sandbox_name(prompt: str) -> str:
    """`agent-fix-the-flaky-test`: the first words of the task."""
    words = re.findall(r"[a-z0-9]+", prompt.lower())[:6]
    return "-".join(["agent", *words])[:60]


# The PATH an agent's turn runs with, plus the dirs tools install into. Sent as the
# sandbox's PATH on every create, so a tool installed in ~/.local/bin needs no symlink.
TOOL_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/snap/bin"
TOOL_PATH_EXTRA = "/home/user/.local/bin:/home/user/.cargo/bin:/home/user/go/bin"


def sandbox_env(env: dict[str, str] | None) -> dict[str, str]:
    """The sandbox's env: the config's forwarded variables, then the tool PATH.

    Harbor always sends PATH itself, so a forwarded variable can never shadow it (and a
    local PATH from your own machine can never leak onto the sandbox)."""
    return {**(env or {}), "PATH": f"{TOOL_PATH}:{TOOL_PATH_EXTRA}"}


def to_snapshot(s: SavedSnapshot) -> Snapshot:
    return Snapshot(s.name, s.status, s.source_sandbox_id or "", s.size_bytes, s.error, s.created_at)


# Credential material that must never ride inside a snapshot. Credentials travel as
# environment variables (Harbor forwards them at create); the image stays clean.
# SECRET_FILES fail when they exist; SECRET_PATTERN_FILES fail only with a token in them.
SECRET_FILES = '.aws/credentials .netrc .claude/.credentials.json ' \
                '.config/gcloud/application_default_credentials.json'
SECRET_PATTERN_FILES = {'.npmrc': '_authToken|_password',
                        '.docker/config.json': '"auth":'}
# gh's hosts.yml is not on the list: Boat's account environment writes it onto every
# sandbox, so it is environment state, not something the script baked in.


def credential_check_command() -> str:
    """Echo the credential files under $HOME that hold secrets. Never fails on a miss."""
    presence = "; ".join(f'[ -f "$HOME/{f}" ] && echo "{f}"' for f in SECRET_FILES.split())
    greps = "; ".join(f'grep -qsE "{pattern}" "$HOME/{f}" && echo "{f}"'
                      for f, pattern in SECRET_PATTERN_FILES.items())
    return f"{HARBOR_MARK}\n{presence}; {greps}; true"


def to_box(s: Sandbox) -> Box:
    details = (("sandbox", s.name), ("id", s.id), ("state", s.state), ("type", s.type),
               ("environment", s.environment), ("auto-stop", s.archive_after),
               ("desktop", s.desktop_available), ("error", s.error))
    return Box(id=s.id, name=s.name, state=s.state, live=s.state in LIVE, details=details,
               issue=issue(s), cost=s.cost.dollars if s.cost else None, stops_at=s.archive_after,
               labels=dict(s.labels or {}))


def to_agent(c: Conversation) -> Agent:
    return Agent(id=c.id, harness=c.last_harness, model=c.last_model, running=c.running,
                 preview=c.last_prompt_preview or "", prompts=c.prompts,
                 last_active=c.last_prompt_at)


# What a tool call is about, in order: skills and subagents name what they run.
TOOL_ARGS = ("skill", "subagent_type", "description", "command", "file_path", "path", "pattern",
             "url", "query")


def when(timestamp: int | None) -> datetime | None:
    """Boat's millisecond timestamp as a time."""
    return datetime.fromtimestamp(timestamp / 1000, UTC) if timestamp else None


def tool_text(tool: dict) -> str:
    """`Read /home/user/caml` for one tool call: its name and its main argument."""
    use = tool.get("use") or {}
    given = use.get("input") or {}
    args = [str(given[name]) for name in TOOL_ARGS if name in given]
    return " · ".join([use.get("name") or "tool", *args])[:160]


def result_text(result: dict) -> str:
    """A tool's output: text, a list of content blocks, or JSON made readable."""
    content = result.get("content")
    if isinstance(content, list):
        return "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict))
    return readable(str(content or ""))


def readable(text: str) -> str:
    """JSON output shows its text when it has some, or else what kind of thing it is."""
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if not isinstance(data, dict):
        return text
    if isinstance(data.get("content"), str):
        return data["content"]
    name = data.get("fileName") or data.get("filePath") or data.get("path") or ""
    return f"{data.get('type', 'result')}: {name}".rstrip(": ")


def tool_block(tool: dict, outputs: bool = False) -> str:
    """`⚙ Bash · npm test`, and with outputs its output, indented and cut short."""
    head = f"⚙ {tool_text(tool)}"
    result = tool.get("result") if outputs else None
    if not result:
        return head
    lines = result_text(result).splitlines()
    mark = "  ✗ " if result.get("is_error") else "  │ "
    shown = [mark + line[:RESULT_WIDTH] for line in lines[:RESULT_LINES]]
    if len(lines) > RESULT_LINES:
        shown.append(f"  … {len(lines) - RESULT_LINES} more lines")
    return "\n".join([head, *shown])


def other_line(event: SandboxEvent) -> Line:
    data = event.data or {}
    details = " ".join(f"{key}={value}" for key, value in data.items())[:300]
    return Line("info", f"{event.type}: {details}" if details else event.type)


def prompt_line(data: dict) -> Line:
    if data.get("status") == "failed":
        return Line("error", f"{data.get('prompt', '')}\n✗ failed: {data.get('error')}")
    return Line("prompt", data.get("prompt", ""))


def to_line(event: SandboxEvent, outputs: bool = False) -> Line:
    """One event as a line. A response may be text, tool calls, or both; with outputs,
    each tool call carries what it returned (the agent log), else only what it did."""
    data = event.data or {}
    if event.type == "prompt":
        return prompt_line(data)
    if event.type == "steer":
        return Line("steer", data.get("message", ""))
    if event.type != "response":
        return other_line(event)
    parts = [data["content"]] if data.get("content") else []
    parts += [tool_block(tool, outputs) for tool in data.get("tools") or []]
    return Line("response" if data.get("content") else "tool", "\n".join(parts) or "…")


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

    def serve(self, sandbox_id: str, folder: str, command: str, port: int) -> str:
        """Run the repo's serve command for UAT and return its URL.

        The command starts once, in the background: nothing starts if the port already
        answers. The URL is Boat's default, which carries a token, so only someone holding
        the whole URL gets in. It relays to localhost, which also reaches 0.0.0.0 servers.
        """
        script = (f"{HARBOR_MARK}\n(exec 3<>/dev/tcp/127.0.0.1/{port}) 2>/dev/null "
                  f"|| {{ cd {folder} && {command}; }}")
        self.api.command(sandbox_id, CommandRequest(command=script, detached=True))
        request = HostPortRequest(port=port, localhost=True, title="UAT")
        return self.api.host_port(sandbox_id, host_port_request=request).url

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

    def events(self, sandbox_id: str, agent_id: str,
               outputs: bool = False) -> list[tuple[str, Line]]:
        """The agent's whole transcript, oldest first, each line keyed by its event id."""
        found, cursor = [], None
        while len(found) < MAX_EVENTS:
            page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="asc", cursor=cursor,
                                   conversation=agent_id)
            found += page.events
            cursor = page.page_info.next_cursor if page.page_info else None
            if not cursor:
                break
        return [(e.id or "", to_line(e, outputs)) for e in found]

    def sandbox_events(self, sandbox_id: str) -> list[str]:
        """Boat's own events for the sandbox (lifecycle, setup, progress), oldest first:
        the ones outside any conversation."""
        page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="desc")
        mine = [e for e in reversed(page.events) if not e.conversation_id]
        return [f"{datetime.fromtimestamp((e.timestamp or 0) / 1000, UTC):%H:%M:%S}  "
                f"{other_line(e).text.replace(': ', '  ', 1)}" for e in mine]

    def follow(self, sandbox_id: str, agent_id: str, outputs: bool = False):
        """The transcript as it happens: (key, line, keys it replaces), until the caller stops.

        Text comes word by word under a `msg:` key; the stored event that records it
        replaces those keys. An event that changes (a tool's output arrives) comes again
        under the same key.
        """
        written: dict[str, str] = {}
        for frame in stream_events(self.api, sandbox_id, conversation=agent_id):
            if frame.get("type") == "text_delta":
                key = f"msg:{frame.get('messageId')}"
                written[key] = written.get(key, "") + frame.get("text", "")
                yield key, Line("response", written[key]), ()
            elif frame.get("type") == "event":
                event = SandboxEvent.from_dict(frame["event"])
                streamed = tuple(f"msg:{m}" for m in frame.get("streamedMessageIds") or ())
                yield event.id or "", to_line(event, outputs), streamed

    def artifacts(self, sandbox_id: str) -> list[Artifact]:
        """Changed repos and files, then recent images and documents, in one shell call."""
        listing = self._run(sandbox_id, LIST_SCRIPT, "Artifact search").stdout
        rows = [line.partition("\t")[::2] for line in listing.splitlines()]
        images = {path for kind, path in rows if kind == "image"}
        claimed = {path for kind, path in rows if kind in ("file", "image")}
        return [Artifact(kind, path.removeprefix("/home/user/"), path) for kind, path in rows
                if kind in ("diff", "file", "image", "document") and path
                and not (kind == "file" and path in images)  # an image is listed once
                and not (kind == "document" and path in claimed)]  # a changed file wins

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

    def results(self, sandbox_id: str, agent_id: str) -> list[Result]:
        """Every reply with text in it, newest first (tool-only turns have none)."""
        page = self.api.events(sandbox_id, limit=EVENT_LIMIT, sort="desc", type="response",
                               conversation=agent_id)
        return [Result(e.data["content"], when(e.timestamp)) for e in page.events
                if (e.data or {}).get("content")]

    def new_agent(self, sandbox_id: str, order: Order) -> str | None:
        request = PromptRequest(
            provider=order.provider, model=order.model or None, prompt=order.task(), new=True)
        return self.api.prompt(sandbox_id, request).prompt_run.conversation_id

    def start_agent(self, order: Order, auto_stop_seconds: int | None = None,
                    env: dict[str, str] | None = None) -> tuple[str, str]:
        """A new agent with its own new sandbox: this task, repo, provider, and model.

        Creates the sandbox (from a saved snapshot when the order names one; `env` carries
        the tool PATH and the config's forwarded variables; the auto-stop timer is reset by
        Boat while the agent works), sets the git identity, clones the repo, runs the repo's
        own setup command, starts the agent, and records the agent's details in the labels.
        Returns the sandbox id and the agent id.
        """
        request = CreateSandboxRequest(name=sandbox_name(order.prompt), labels=agent_labels(order),
                                       ttl_seconds=auto_stop_seconds,
                                       env=sandbox_env(env), var_from=order.snapshot or None)
        sandbox_id = self.api.create(create_sandbox_request=request).sandbox.id
        try:
            self._wait_live(sandbox_id)
            if script := order.prepare_command(self.identity):
                self._run(sandbox_id, script, "Setup")
            agent_id = self.new_agent(sandbox_id, order)
        except Exception as error:
            labels = {**agent_labels(order), ERROR_LABEL: str(error)[:200]}
            self.api.update(sandbox_id, UpdateSandboxRequest(labels=labels))
            raise
        labels = agent_labels(order, agent_id)
        self.api.update(sandbox_id, UpdateSandboxRequest(labels=labels))
        return sandbox_id, agent_id

    def connect_live(self, url: str) -> LiveLink:
        """Register the tunnel. Replaces Harbor's own old webhook, never anyone else's."""
        for old in self.api.list_webhooks().webhooks:
            if old.name == LIVE_WEBHOOK:
                self.api.delete_webhook(old.id)
        request = WebhookCreateRequest(name=LIVE_WEBHOOK, url=f"{url}/webhook",
                                       events=list(WebhookEventType))
        made = self.api.create_webhook(webhook_create_request=request)
        return LiveLink(made.webhook.id, made.secret)

    def disconnect_live(self, link: LiveLink) -> None:
        self.api.delete_webhook(link.webhook_id)

    def agent_of(self, box: Box) -> Agent | None:
        """The sandbox's agent: its live conversation when it's up, else what its labels say."""
        if box.live:
            agents = self.agents(box.id)  # most recently prompted first
            mine = box.labels.get(AGENT_LABEL)
            found = next((a for a in agents if a.id == mine), agents[0] if agents else None)
            if found:
                return found
        return agent_from_labels(box.labels)

    def wake(self, sandbox_id: str) -> None:
        """Start the sandbox if it's stopped, and wait until it's up."""
        if self.api.get(sandbox_id).sandbox.state not in LIVE:
            self.api.resume(sandbox_id)
        self._wait_live(sandbox_id)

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

    # Snapshots

    def snapshots(self) -> list[Snapshot]:
        return [to_snapshot(s) for s in self.api.list_saved_snapshots().snapshots]

    def snapshot(self, name: str) -> Snapshot:
        return to_snapshot(self.api.get_saved_snapshot(name).snapshot)

    def save_snapshot(self, sandbox_id: str, name: str) -> None:
        """Freeze the sandbox under this name. Boat answers at once and finishes later.

        A name that is already taken is replaced once the new save is ready, so the base
        image stays one snapshot."""
        request = SavedSnapshotSaveRequest(sandbox_id=sandbox_id, name=name)
        self.api.save_saved_snapshot(saved_snapshot_save_request=request)

    def wait_snapshot(self, name: str, poll: float = SNAPSHOT_POLL_SECONDS,
                      timeout: float = SNAPSHOT_TIMEOUT_SECONDS) -> Snapshot:
        """Check a save until Boat says ready or failed."""
        deadline = time.monotonic() + timeout
        while (snapshot := self.snapshot(name)).status == "saving":
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Snapshot {name} still saving after {timeout:.0f}s")
            time.sleep(poll)
        return snapshot

    def delete_snapshot(self, name: str) -> None:
        self.api.delete_saved_snapshot(name)

    # The base image

    def build_box(self, script: str, auto_stop_seconds: int | None) -> str:
        """A fresh sandbox from nothing whose only job is to become the base image.

        Boat runs the script itself in the background (`setup_script`), so there is no
        command-length ceiling, and the sandbox never carries an agent."""
        request = CreateSandboxRequest(name="base-build", ttl_seconds=auto_stop_seconds,
                                       labels={"harbor/base": "building"},
                                       env=sandbox_env(None), setup_script=script)
        return self.api.create(create_sandbox_request=request).sandbox.id

    def setup_state(self, sandbox_id: str) -> tuple[str, str]:
        """The builder sandbox's setup as (status, error): pending, running, done, or failed."""
        sandbox = self.api.get(sandbox_id).sandbox
        return sandbox.setup_status or "pending", sandbox.setup_error or ""

    def credential_files(self, sandbox_id: str) -> list[str]:
        """The well-known credential files sitting on the sandbox's disk, if any."""
        result = self._run(sandbox_id, credential_check_command(), "Check")
        return result.stdout.split()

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
