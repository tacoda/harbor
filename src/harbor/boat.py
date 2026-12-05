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
from urllib.parse import urlsplit

from boat_sdk import ApiClient, Configuration
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.boat_helpers import exec_command, stream_events
from boat_sdk.models.command_request import CommandRequest
from boat_sdk.models.conversation import Conversation
from boat_sdk.models.create_sandbox_environment_request import CreateSandboxEnvironmentRequest
from boat_sdk.models.create_sandbox_request import CreateSandboxRequest
from boat_sdk.models.host_port_request import HostPortRequest
from boat_sdk.models.prompt_request import PromptRequest
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_environment import SandboxEnvironment
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.saved_snapshot import SavedSnapshot
from boat_sdk.models.saved_snapshot_save_request import SavedSnapshotSaveRequest
from boat_sdk.models.set_environment_secret_file_request import SetEnvironmentSecretFileRequest
from boat_sdk.models.set_environment_var_request import SetEnvironmentVarRequest
from boat_sdk.models.ssh_key_request import SshKeyRequest
from boat_sdk.models.steer_request import SteerRequest
from boat_sdk.models.telemetry_set_request import TelemetrySetRequest
from boat_sdk.models.update_sandbox_environment_request import UpdateSandboxEnvironmentRequest
from boat_sdk.models.update_sandbox_request import UpdateSandboxRequest
from boat_sdk.models.webhook_create_request import WebhookCreateRequest
from boat_sdk.models.webhook_event_type import WebhookEventType

from harbor.core import (
    Agent,
    Artifact,
    Box,
    Environment,
    GitIdentity,
    Line,
    Order,
    OtelExport,
    Result,
    Snapshot,
    SshTarget,
    Webhook,
    error_text,
    variable_names,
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
# Boat answers conversation and command calls only for a sandbox that is up.
LIVE = {"ready", "idle", "running"}
HARBOR_MARK = "# harbor"  # first line of every command Harbor runs on a sandbox
LIVE_WEBHOOK = "harbor-live"  # the webhook Harbor registers for its tunnel
TUNNEL_HOST = ".trycloudflare.com"


@dataclass(frozen=True)
class LiveLink:
    """What connect_live registered, so disconnect_live can remove exactly that."""

    webhook_id: str
    secret: str  # the webhook's signing secret; Boat shows it only once
    otel: bool  # whether the OTel export now points at the tunnel
    note: str = ""  # why OTel is off, when it is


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
' "$f"; done
find ~/harbor-evidence -type f -not -iname '*.png' -not -iname '*.jpg' 2>/dev/null | head -50 |
  while read -r f; do printf 'evidence	%s
' "$f"; done""".replace("BASE", BASE)
EVIDENCE_ROOT = "~/harbor-evidence"
# Runs the repo's evidence command on the desktop while recording it. The command can save
# its own files into $EVIDENCE_DIR; its output and a last screenshot land there too.
EVIDENCE_SCRIPT = r"""dir=@DIR@
mkdir -p "$dir" && cd @FOLDER@ || exit 1
export DISPLAY=:0 EVIDENCE_DIR="$dir"
ascii-record-desktop start "$dir/run.mp4" >/dev/null 2>&1 && rec=1
( @COMMAND@ ) > "$dir/output.txt" 2>&1; status=$?
{ import -window root "$dir/screen.png" || scrot "$dir/screen.png"; } >/dev/null 2>&1
[ -n "$rec" ] && ascii-record-desktop stop >/dev/null 2>&1
exit $status"""
PROVIDERS = ["claude", "codex", "pi", "opencode", "prime-agent", "kimi", "mistral", "antigravity"]


def issue(s: Sandbox) -> str | None:
    """The first thing about a sandbox that needs a person, if any."""
    problems = [
        (s.state in ("error", "cancelled"), f"{s.state}: {s.error}"),
        (s.health == "degraded", f"degraded: {s.health_reason}"),
        (s.setup_status == "failed", f"setup failed: {s.setup_error}"),
    ]
    return next((text for found, text in problems if found), None)


AGENT_LABEL = "harbor/agent"  # the agent's conversation id, once it has started


def agent_labels(order: Order, agent_id: str | None = None) -> dict[str, str]:
    """What a sandbox remembers about its agent, so a stopped one still shows its task."""
    labels = {"harbor/harness": order.provider, "harbor/model": order.model,
              "harbor/repo": order.repo, "harbor/task": order.prompt.splitlines()[0][:200],
              "harbor/snapshot": order.snapshot, "harbor/environment": order.environment}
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


def to_box(s: Sandbox) -> Box:
    details = (("sandbox", s.name), ("id", s.id), ("state", s.state), ("type", s.type),
               ("environment", s.environment), ("auto-stop", s.archive_after),
               ("desktop", s.desktop_available), ("error", s.error))
    return Box(id=s.id, name=s.name, state=s.state, live=s.state in LIVE, details=details,
               issue=issue(s), cost=s.cost.dollars if s.cost else None, stops_at=s.archive_after,
               labels=dict(s.labels or {}))


PASSES = (("pass_github", "github"), ("pass_secrets", "secrets"),
          ("pass_sandbox_credentials", "sandbox credentials"),
          ("pass_agents_credentials", "agent credentials"))


def to_environment(e: SandboxEnvironment) -> Environment:
    passes = () if e.safe_for_third_parties else tuple(
        name for field, name in PASSES if getattr(e, field))
    return Environment(str(e.id), e.name, default=e.is_default, version=e.latest_version_number,
                       sandboxes=sum(v.sandbox_count for v in e.versions), passes=passes,
                       variables=variable_names(e.env_contents or ""),
                       files=tuple(f.path for f in e.secret_files or ()))


def to_snapshot(s: SavedSnapshot) -> Snapshot:
    return Snapshot(s.name, s.status, s.source_sandbox_id or "", s.size_bytes, s.error, s.created_at)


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

    def evidence(self, sandbox_id: str, folder: str, command: str, stamp: str) -> str:
        """Run the repo's evidence command, recorded, and return the folder it filled."""
        folder_out = f"{EVIDENCE_ROOT}/{stamp}"
        script = (EVIDENCE_SCRIPT.replace("@DIR@", folder_out).replace("@FOLDER@", folder)
                  .replace("@COMMAND@", command))
        self._run(sandbox_id, script, "Evidence")
        return folder_out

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
        """Changed repos and files, and recent images, found by one shell call."""
        listing = self._run(sandbox_id, LIST_SCRIPT, "Artifact search").stdout
        rows = [line.partition("\t")[::2] for line in listing.splitlines()]
        images = {path for kind, path in rows if kind == "image"}
        return [Artifact(kind, path.removeprefix("/home/user/"), path) for kind, path in rows
                if kind in ("diff", "file", "image", "evidence") and path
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

    def start_agent(self, order: Order, auto_stop_seconds: int | None = None) -> tuple[str, str]:
        """A new agent with its own new sandbox: this task, repo, provider, and model.

        Creates the sandbox (with the auto-stop timer, which Boat resets while the agent
        works), sets the git identity, clones the repo, starts the agent, and records the
        agent's details in the sandbox's labels. Returns the sandbox id and the agent id.
        """
        request = CreateSandboxRequest(name=sandbox_name(order.prompt), labels=agent_labels(order),
                                       ttl_seconds=auto_stop_seconds,
                                       var_from=order.snapshot or None,
                                       environment=order.environment or None)
        sandbox_id = self.api.create(create_sandbox_request=request).sandbox.id
        self._wait_live(sandbox_id)
        if script := order.prepare_command(self.identity):
            self._run_setup(sandbox_id, script)
        agent_id = self.new_agent(sandbox_id, order)
        labels = agent_labels(order, agent_id)
        self.api.update(sandbox_id, UpdateSandboxRequest(labels=labels))
        return sandbox_id, agent_id

    # Snapshots

    def snapshots(self) -> list[Snapshot]:
        return [to_snapshot(s) for s in self.api.list_saved_snapshots().snapshots]

    def snapshot(self, name: str) -> Snapshot:
        return to_snapshot(self.api.get_saved_snapshot(name))

    def save_snapshot(self, sandbox_id: str, name: str) -> None:
        """Freeze the sandbox under this name. Boat answers at once and finishes later."""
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

    # Environments: Harbor reads names, never values

    def environments(self) -> list[Environment]:
        return [to_environment(e) for e in self.api.environments().environments]

    def create_environment(self, name: str, safe: bool = True) -> None:
        request = CreateSandboxEnvironmentRequest(name=name, safe_for_third_parties=safe)
        self.api.create_environment(create_sandbox_environment_request=request)

    def delete_environment(self, environment_id: str) -> None:
        self.api.delete_environment(environment_id)

    def set_safe(self, environment_id: str, safe: bool) -> None:
        """Safe for third parties: its sandboxes get nothing of yours."""
        self.api.update_environment(environment_id,
                                    UpdateSandboxEnvironmentRequest(safe_for_third_parties=safe))

    def set_variable(self, environment_id: str, key: str, value: str) -> None:
        request = SetEnvironmentVarRequest(value=value)
        self.api.set_environment_var(environment_id, key, set_environment_var_request=request)

    def delete_variable(self, environment_id: str, key: str) -> None:
        self.api.delete_environment_var(environment_id, key)

    def set_secret_file(self, environment_id: str, path: str, contents: str) -> None:
        request = SetEnvironmentSecretFileRequest(path=path, contents=contents)
        self.api.set_environment_secret_file(environment_id,
                                             set_environment_secret_file_request=request)

    def delete_secret_file(self, environment_id: str, path: str) -> None:
        self.api.delete_environment_secret_file(path, environment_id)

    def upgrade_environment(self, environment_id: str) -> tuple[int, int]:
        """Move its sandboxes to the latest version. Returns (moved, failed)."""
        answer = self.api.upgrade_environment(environment_id)
        return answer.upgraded, answer.failed

    # Live events: one webhook and the OTel export, pointed at Harbor's tunnel

    def connect_live(self, url: str, token: str) -> LiveLink:
        """Register the tunnel. Replaces Harbor's own old webhook, never anyone else's."""
        for old in self.api.list_webhooks().webhooks:
            if old.name == LIVE_WEBHOOK:
                self.api.delete_webhook(old.id)
        request = WebhookCreateRequest(name=LIVE_WEBHOOK, url=f"{url}/webhook",
                                       events=list(WebhookEventType))
        made = self.api.create_webhook(webhook_create_request=request)
        otel, note = self._point_otel(url, token)
        return LiveLink(made.webhook.id, made.secret, otel, note)

    def _point_otel(self, url: str, token: str) -> tuple[bool, str]:
        """Set the OTel export to the tunnel, unless someone else's export is there."""
        try:
            current = self.api.get_telemetry().telemetry
            host = (urlsplit(current.endpoint).hostname or "") if current else ""
            if current and not host.endswith(TUNNEL_HOST):
                return False, f"OTel already goes to {host}; Harbor left it alone."
            headers = {"Authorization": f"Bearer {token}"}
            request = TelemetrySetRequest(endpoint=url, headers=headers)
            self.api.set_telemetry(telemetry_set_request=request)
            return True, ""
        except Exception as error:  # noqa: BLE001 - webhooks still work without OTel
            return False, f"OTel is off: {error_text(error)}"

    def webhooks(self) -> list[Webhook]:
        return [Webhook(w.id, w.name, w.url, len(w.events or ()))
                for w in self.api.list_webhooks().webhooks]

    def add_webhook(self, name: str, url: str) -> str:
        """Register an endpoint for every event type. Returns its secret: Boat shows it once."""
        request = WebhookCreateRequest(name=name, url=url, events=list(WebhookEventType))
        return self.api.create_webhook(webhook_create_request=request).secret

    def delete_webhook(self, webhook_id: str) -> None:
        self.api.delete_webhook(webhook_id)

    def rotate_webhook(self, webhook_id: str) -> str:
        return self.api.rotate_webhook_signing_secret(webhook_id).secret

    def telemetry(self) -> OtelExport | None:
        current = self.api.get_telemetry().telemetry
        if not current:
            return None
        error = current.last_error.message if current.last_error else ""
        return OtelExport(current.endpoint, current.last_export_at, error or "")

    def set_telemetry(self, endpoint: str, headers: dict[str, str]) -> str:
        """Point the export somewhere. Boat sends a test export at once; returns how it went."""
        request = TelemetrySetRequest(endpoint=endpoint, headers=headers or None)
        test = self.api.set_telemetry(telemetry_set_request=request).test
        if test.ok:
            return "Test export went through."
        return f"Test export failed: {test.status or ''} {test.message or ''}".strip()

    def delete_telemetry(self) -> None:
        self.api.delete_telemetry()

    def disconnect_live(self, link: LiveLink) -> None:
        self.api.delete_webhook(link.webhook_id)
        if link.otel:
            self.api.delete_telemetry()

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
