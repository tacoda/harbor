"""Settings, read from ~/.config/harbor/config.toml. Every key is optional.

The Boat API key comes from the env var `token_env` names, or else from
`api_key` in this file (keep the file private: `chmod 600`). `git` names a gitconfig profile file: its user.name and user.email go onto
every sandbox, and its `-i` SSH key is the key for `ssh` into a sandbox.
"""

import json
import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from harbor.boat import Boat
from harbor.core import GitIdentity
from harbor.local import DEFAULT_KEY, git_identity, list_repos, profile_key

CONFIG_PATH = Path(os.getenv("HARBOR_CONFIG", "~/.config/harbor/config.toml")).expanduser()
KEYS = {"token_env", "api_key", "base_url", "git", "repo_owners", "gh_user", "ssh_key", "auto_stop_minutes",
        "snapshot", "live_events", "repo"}
REPO_KEYS = {"setup", "serve", "port"}


@dataclass(frozen=True)
class RepoCommands:
    """One repo's own commands, from its codebase: usually make targets or scripts."""

    setup: str = ""  # runs in the clone before the agent starts; a failure stops the start
    serve: str = ""  # runs the project for UAT
    port: int | None = None  # where serve listens

    @property
    def servable(self) -> bool:
        return bool(self.serve and self.port)


@dataclass(frozen=True)
class Settings:
    token_env: str = "BOAT_API_KEY"
    api_key: str | None = field(default=None, repr=False)  # used when token_env is unset
    base_url: str | None = None
    git: str | None = None  # gitconfig profile file, e.g. ~/.gitconfig-tacoda
    repo_owners: tuple[str, ...] = ()  # gh owners for the repo list; yours when empty
    gh_user: str | None = None  # gh account to list repos as; the active one when unset
    ssh_key: str | None = None  # private key for ssh; the profile's -i key when unset
    auto_stop_minutes: int = 30  # an idle agent's sandbox stops after this; 0 means never
    snapshot: str = "base"  # new agents start from the latest saved snapshot of this name

    def base_for(self, ready: list[str]) -> str:
        """The snapshot a new agent starts from: the base when one is ready, else none."""
        return self.snapshot if self.snapshot in ready else ""
    live_events: bool = False  # receive Boat's webhooks and OTel through a cloudflared tunnel
    repo: dict[str, RepoCommands] = field(default_factory=dict)  # owner/name -> its commands

    def commands_for(self, repo: str) -> RepoCommands:
        return self.repo.get(repo, RepoCommands())

    @property
    def auto_stop_seconds(self) -> int | None:
        return self.auto_stop_minutes * 60 or None

    @property
    def key(self) -> str:
        return self.ssh_key or profile_key(self.git) or DEFAULT_KEY

    def identity(self) -> GitIdentity | None:
        return git_identity(self.git) if self.git else None

    def repos(self) -> list[str]:
        return list_repos(self.repo_owners, self.gh_user)

    @property
    def token(self) -> str | None:
        """The Boat API key: the env var when it's set, else the config's `api_key`."""
        return os.environ.get(self.token_env) or self.api_key

    def connect(self) -> Boat:
        """Build the Boat client. No network call happens here."""
        if not self.token:
            raise ValueError(f"Set api_key in {CONFIG_PATH} or {self.token_env}. Create a key "
                             "at https://boat.dev/dashboard?tab=api-keys")
        return Boat.connect(self.token, self.base_url, self.identity())


def init(path: Path, api_key: str) -> None:
    """Write a config holding the API key, readable only by you. Never overwrites one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as file:
        file.write(f"api_key = {json.dumps(api_key)}\n")


def load(path: Path = CONFIG_PATH) -> Settings:
    if not path.exists():
        return Settings()
    raw = tomllib.loads(path.read_text())
    unknown = set(raw) - KEYS
    if unknown:
        raise ValueError(f"{path}: unknown keys {', '.join(sorted(unknown))}")
    return Settings(**{**raw, "repo_owners": tuple(raw.get("repo_owners", ())),
                       "repo": repo_commands(path, raw.get("repo", {}))})


def repo_commands(path: Path, tables: dict) -> dict[str, RepoCommands]:
    """`[repo."owner/name"]` tables: setup, serve, and port."""
    for name, table in tables.items():
        unknown = set(table) - REPO_KEYS
        if unknown:
            raise ValueError(f"{path}: repo {name}: unknown keys {', '.join(sorted(unknown))}")
    return {name: RepoCommands(**table) for name, table in tables.items()}
