"""Settings, read from ~/.config/harbor/config.toml. Every key is optional.

The file never holds a secret: `token_env` names the env var with the Boat API
key. `git` names a gitconfig profile file: its user.name and user.email go onto
every sandbox, and its `-i` SSH key is the key for `ssh` into a sandbox. `env`
names local env vars to copy onto every sandbox. `snapshot` names the saved
snapshot new agents start from, and `base` is the shell script that builds it
(with `harbor base`), so a new agent starts with your tools already installed.
"""

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from harbor.boat import Boat
from harbor.core import GitIdentity
from harbor.local import DEFAULT_KEY, git_identity, list_repos, profile_key

CONFIG_PATH = Path(os.getenv("HARBOR_CONFIG", "~/.config/harbor/config.toml")).expanduser()
KEYS = {"token_env", "base_url", "git", "repo_owners", "gh_user", "ssh_key", "auto_stop_minutes",
        "env", "snapshot", "base", "live_events", "repo"}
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
    base_url: str | None = None
    git: str | None = None  # gitconfig profile file, e.g. ~/.gitconfig-tacoda
    repo_owners: tuple[str, ...] = ()  # gh owners for the repo list; yours when empty
    gh_user: str | None = None  # gh account to list repos as; the active one when unset
    ssh_key: str | None = None  # private key for ssh; the profile's -i key when unset
    auto_stop_minutes: int = 30  # an idle agent's sandbox stops after this; 0 means never
    env: tuple[str, ...] = ()  # local env var names, copied onto every sandbox (MCP credentials)
    snapshot: str = ""  # the saved snapshot new agents start from, e.g. "base"; empty starts from nothing
    base: str = ""  # shell script that builds the base image, run by `harbor base`
    live_events: bool = False  # refresh at once on Boat's webhooks, through a cloudflared tunnel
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

    def env_values(self) -> dict[str, str]:
        """The `env` vars, read from your environment now. A missing one is an error."""
        missing = [name for name in self.env if not os.environ.get(name)]
        if missing:
            raise ValueError(f"Set {', '.join(missing)}: env in {CONFIG_PATH} names them")
        return {name: os.environ[name] for name in self.env}

    def connect(self) -> Boat:
        """Build the Boat client. No network call happens here."""
        token = os.environ.get(self.token_env)
        if not token:
            raise ValueError(f"Set {self.token_env}. Create a key at "
                             "https://boat.dev/dashboard?tab=api-keys")
        return Boat.connect(token, self.base_url, self.identity())


def load(path: Path = CONFIG_PATH) -> Settings:
    if not path.exists():
        return Settings()
    raw = tomllib.loads(path.read_text())
    unknown = set(raw) - KEYS
    if unknown:
        raise ValueError(f"{path}: unknown keys {', '.join(sorted(unknown))}")
    return Settings(**{**raw, "repo_owners": tuple(raw.get("repo_owners", ())),
                       "env": tuple(raw.get("env", ())),
                       "repo": repo_commands(path, raw.get("repo", {}))})


def repo_commands(path: Path, tables: dict) -> dict[str, RepoCommands]:
    """`[repo."owner/name"]` tables: setup, serve, and port."""
    for name, table in tables.items():
        unknown = set(table) - REPO_KEYS
        if unknown:
            raise ValueError(f"{path}: repo {name}: unknown keys {', '.join(sorted(unknown))}")
    return {name: RepoCommands(**table) for name, table in tables.items()}
