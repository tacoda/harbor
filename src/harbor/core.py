"""Harbor's own small types: a box (a Boat sandbox), an agent in it, and an order.

The Boat module turns SDK models into these, so the app and the CLI never see
a vendor model.
"""

import json
import re
import shlex
from dataclasses import dataclass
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


@dataclass(frozen=True)
class Agent:
    id: str
    harness: str | None
    model: str | None
    running: bool
    preview: str = ""
    prompts: int | None = None
    last_active: datetime | None = None
    reply: str = ""  # what it said last, once its turn is over

    @property
    def asks(self) -> bool:
        """Its last reply ends in a question: it waits on an answer."""
        return self.reply.rstrip().endswith("?")


@dataclass(frozen=True)
class Line:
    kind: str  # prompt, steer, response, or info
    text: str


@dataclass(frozen=True)
class Snapshot:
    """A saved snapshot: a sandbox frozen under a name, to start new sandboxes from."""

    name: str
    status: str  # saving, ready, or failed
    source: str = ""  # the sandbox it was saved from
    size_bytes: int | None = None
    error: str | None = None


@dataclass(frozen=True)
class Artifact:
    """Something an agent made on a sandbox: a repo diff, a file, an image, or a log."""

    kind: str  # diff, file, image, conversation, or commands
    title: str
    ref: str = ""  # a path for diff, file, and image; an agent id for conversation


@dataclass(frozen=True)
class Update:
    """One change to a transcript: a new or changed line, or more text for a line."""

    key: str  # the same key replaces (or, with append, extends) the same line
    line: Line
    append: bool = False
    drop: tuple[str, ...] = ()  # lines this one supersedes


class Transcript:
    """An agent's conversation as it streams in, in arrival order."""

    def __init__(self):
        self.entries: dict[str, Line] = {}

    def apply(self, update: Update) -> None:
        for key in update.drop:
            self.entries.pop(key, None)
        old = self.entries.get(update.key)
        if update.append and old:
            self.entries[update.key] = Line(old.kind, old.text + update.line.text)
        else:
            self.entries[update.key] = update.line

    def lines(self) -> list[Line]:
        return list(self.entries.values())


@dataclass(frozen=True)
class Order:
    """Start an agent: this task, on this repo, in this boat, with this provider and model."""

    prompt: str
    provider: str
    model: str = ""
    repo: str = ""
    boat: str = ""  # the boat (sandbox) id or name; start_agent needs one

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
        return " && ".join(steps) or None

    def task(self) -> str:
        if not self.repo:
            return self.prompt
        # The user's words come first, so previews show the task, not this note.
        return f"{self.prompt}\n\n(The repository {self.repo} is cloned at {self.folder}.)"
