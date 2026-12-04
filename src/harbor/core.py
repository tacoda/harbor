"""Harbor's own small types: a box (a Boat sandbox), an agent in it, and an order.

The Boat module turns SDK models into these, so the app and the CLI never see
a vendor model.
"""

import re
import shlex
from dataclasses import dataclass, field
from datetime import datetime

# owner/name only: the value goes into a shell script.
REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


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


@dataclass(frozen=True)
class Line:
    kind: str  # prompt, steer, response, or info
    text: str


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
    """Do this task, on this repo, in this box, with this provider and model."""

    prompt: str
    provider: str
    model: str = ""
    repo: str = ""
    sandbox: str = ""  # existing box id or name; blank creates a new one
    name: str = ""
    snapshot: str = ""  # Boat saved snapshot name, id, or share code to start from
    env: dict[str, str] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)  # box path -> contents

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
        return f"The repository {self.repo} is cloned at {self.folder}. Work there.\n\n{self.prompt}"
