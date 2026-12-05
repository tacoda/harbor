"""Harbor's own small types: a box (a Boat sandbox), an agent in it, and an order.

The Boat module turns SDK models into these, so the app and the CLI never see
a vendor model.
"""

import json
import re
import shlex
from dataclasses import dataclass, field
from datetime import datetime

# owner/name only: the value goes into a shell script.
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def error_text(error: Exception) -> str:
    """What went wrong, short. For a Boat API error, Boat's own message, not the HTTP dump."""
    try:
        return f"{json.loads(error.body)['message']} ({error.status})"
    except (AttributeError, TypeError, ValueError, KeyError):
        return str(error)[:300]


def parse_repo(text: str) -> str:
    """Accept `owner/name` or a GitHub URL. Raise ValueError otherwise."""
    repo = re.sub(r"^(https://)?github\.com/", "", text.strip()).removesuffix(".git")
    if not REPO.match(repo):
        raise ValueError(f"Repo must look like owner/name, not {text!r}")
    return repo


@dataclass(frozen=True)
class GitIdentity:
    """Who commits on a box: the user.name and user.email of a git profile."""

    name: str
    email: str

    def command(self) -> str:
        name, email = shlex.quote(self.name), shlex.quote(self.email)
        return f"git config --global user.name {name} && git config --global user.email {email}"


@dataclass(frozen=True)
class SshTarget:
    """Where `ssh` connects. The host key is pinned, never trusted on first use."""

    host: str
    port: int
    user: str
    host_key: str | None


@dataclass(frozen=True)
class Box:
    id: str
    name: str
    state: str
    live: bool  # can run agents right now
    details: tuple[tuple[str, object], ...] = ()
    issue: str | None = None  # why it needs a person: an error, degraded health, failed setup
    cost: float | None = None  # dollars this month, when the backend reports it
    stops_at: datetime | None = None  # when it stops by itself, when it will
    labels: dict[str, str] = field(default_factory=dict)  # what Harbor recorded about its agent


@dataclass(frozen=True)
class Result:
    """One reply an agent wrote: the text of a turn, and when."""

    text: str
    at: datetime | None = None


@dataclass(frozen=True)
class Agent:
    id: str
    harness: str | None
    model: str | None
    running: bool
    preview: str = ""
    prompts: int | None = None
    last_active: datetime | None = None
    results: tuple["Result", ...] = ()  # what it has written, newest first

    @property
    def reply(self) -> str:
        """What it said last."""
        return self.results[0].text if self.results else ""

    @property
    def asks(self) -> bool:
        """Its last reply ends in a question: it waits on an answer."""
        return self.reply.rstrip().endswith("?")


@dataclass(frozen=True)
class Line:
    kind: str  # prompt, steer, response, or info
    text: str


@dataclass(frozen=True)
class Artifact:
    """Something an agent made on a sandbox: a repo diff, a file, an image, or a log."""

    kind: str  # diff, file, image, conversation, or commands
    title: str
    ref: str = ""  # a path for diff, file, and image; an agent id for conversation


@dataclass(frozen=True)
class Order:
    """Start an agent: this task, on this repo, with this provider and model."""

    prompt: str
    provider: str
    model: str = ""
    repo: str = ""
    snapshot: str = ""  # a saved snapshot to start the sandbox from; empty starts from nothing
    environment: str = ""  # a Boat environment by name; empty uses your default one
    setup: str = ""  # the repo's own setup command, run in the clone before the agent starts

    @property
    def folder(self) -> str:
        return "~/" + self.repo.split("/")[1]

    def clone_command(self) -> str:
        """Clone once. A second order on the same box reuses the folder."""
        url = f"https://github.com/{self.repo}.git"
        return (f"[ -d {self.folder} ] || gh repo clone {self.repo} {self.folder}"
                f" || git clone {url} {self.folder}")

    def prepare_command(self, identity: GitIdentity | None) -> str | None:
        """Shell setup before the agent starts: git identity, then the repo clone."""
        steps = [identity.command()] if identity else []
        steps += [self.clone_command()] if self.repo else []
        steps += [f"cd {self.folder} && {self.setup}"] if self.repo and self.setup else []
        return " && ".join(steps) or None

    def task(self) -> str:
        if not self.repo:
            return self.prompt
        # The user's words come first, so previews show the task, not this note.
        return f"{self.prompt}\n\n(The repository {self.repo} is cloned at {self.folder}.)"


SNAPSHOT_NAME = re.compile(r"[a-z0-9-]{1,63}")


@dataclass(frozen=True)
class Snapshot:
    """A sandbox frozen under a name. New agents can start from it."""

    name: str
    status: str  # saving, ready, or failed
    source: str = ""  # the sandbox it was saved from
    size_bytes: int | None = None
    error: str | None = None
    created: datetime | None = None


@dataclass(frozen=True)
class Environment:
    """A Boat environment: what a sandbox gets passed in. Names only, never values."""

    id: str
    name: str
    default: bool = False
    version: int = 1
    sandboxes: int = 0  # active sandboxes on any of its versions
    passes: tuple[str, ...] = ()  # github, secrets, sandbox credentials, agent credentials
    variables: tuple[str, ...] = ()  # variable names only
    files: tuple[str, ...] = ()  # secret file paths only


ENV_KEY = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=", re.MULTILINE)


def variable_names(env_contents: str) -> tuple[str, ...]:
    """The keys of .env-style content. The values never leave this function."""
    return tuple(ENV_KEY.findall(env_contents))


@dataclass(frozen=True)
class Webhook:
    """An account-wide endpoint Boat posts sandbox lifecycle events to."""

    id: str
    name: str
    url: str
    events: int  # how many event types it gets


@dataclass(frozen=True)
class OtelExport:
    """The account's one OTel destination. Its headers never come back from Boat."""

    endpoint: str
    last_export: datetime | None = None
    error: str = ""


# The words Boat's CLI and dashboard show for its API states (docs.boat.dev/concepts).
STATE_WORDS = {"provisioning": "starting", "provisioned": "starting", "archiving": "stopping",
               "archived": "stopped"}


def state_word(state: str) -> str:
    return STATE_WORDS.get(state, state)


def snapshot_name_problem(name: str) -> str | None:
    """Why Boat would refuse this snapshot name, or None when it's fine."""
    if SNAPSHOT_NAME.fullmatch(name):
        return None
    return "A saved snapshot's name is 1-63 lowercase letters, digits, or dashes."
