"""Accounts and workspaces, read from ~/.config/harbor/config.toml.

An account is a backend plus the env var that holds its token. The file never
holds a secret. A workspace picks an account and owns the boxes that carry its
label, so two workspaces on one account still show different boxes. A workspace
can also name a git profile (a gitconfig file): its user.name and user.email go
onto every box, and its `-i` SSH key is the key for `ssh` into a box.

With no config file, Harbor has one workspace on Boat with BOAT_API_KEY that
shows every sandbox.
"""

import os
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from harbor.boat import Boat
from harbor.core import Backend, GitIdentity
from harbor.local import DEFAULT_KEY, git_identity, profile_key
from harbor.sprites import Sprites

CONFIG_PATH = Path(os.getenv("HARBOR_CONFIG", "~/.config/harbor/config.toml")).expanduser()
TOKEN_ENV = {"boat": "BOAT_API_KEY", "sprites": "SPRITE_TOKEN"}
# Workspace names go into labels, so keep them plain.
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,30}$")


@dataclass(frozen=True)
class Account:
    name: str
    backend: str
    token_env: str
    base_url: str | None = None
    agents: dict[str, str] = field(default_factory=dict)  # Sprites provider commands


@dataclass(frozen=True)
class Workspace:
    name: str
    account: Account
    scoped: bool = True  # False only for the no-config default: show every box
    git: str | None = None  # gitconfig profile file, e.g. ~/.gitconfig-tacoda
    repo_owners: tuple[str, ...] = ()  # gh owners for the repo list; yours when empty
    gh_user: str | None = None  # gh account to list repos as; the active one when unset
    ssh_key: str | None = None  # private key for ssh; the profile's -i key when unset

    @property
    def title(self) -> str:
        return f"{self.name} ({self.account.name} · {self.account.backend})"

    @property
    def key(self) -> str:
        return self.ssh_key or profile_key(self.git) or DEFAULT_KEY

    def identity(self) -> GitIdentity | None:
        return git_identity(self.git) if self.git else None

    def connect(self) -> Backend:
        """Build the backend. No network call happens here."""
        token = os.environ.get(self.account.token_env)
        if not token:
            raise ValueError(f"Set {self.account.token_env} for account {self.account.name}.")
        label, url = (self.name if self.scoped else None), self.account.base_url
        if self.account.backend == "boat":
            return Boat.connect(token, url, label, self.identity())
        return Sprites(Sprites.client(token, url), self.account.agents, label, self.identity())


def parse_account(name: str, raw: dict) -> Account:
    backend = raw.get("backend")
    if backend not in TOKEN_ENV:
        raise ValueError(f"accounts.{name}: backend must be one of {', '.join(TOKEN_ENV)}")
    return Account(name=name, backend=backend, token_env=raw.get("token_env", TOKEN_ENV[backend]),
                   base_url=raw.get("base_url"), agents=raw.get("agents", {}))


def parse_workspace(name: str, raw: dict, accounts: dict[str, Account]) -> Workspace:
    if not NAME.match(name):
        raise ValueError(f"workspaces.{name}: use lowercase letters, digits, and hyphens")
    if raw.get("account") not in accounts:
        raise ValueError(f"workspaces.{name}: account must be one of {', '.join(accounts)}")
    return Workspace(name=name, account=accounts[raw["account"]], git=raw.get("git"),
                     repo_owners=tuple(raw.get("repo_owners", ())), gh_user=raw.get("gh_user"),
                     ssh_key=raw.get("ssh_key"))


def load(path: Path = CONFIG_PATH) -> list[Workspace]:
    if not path.exists():
        return [Workspace("boat", Account("boat", "boat", TOKEN_ENV["boat"]), scoped=False)]
    data = tomllib.loads(path.read_text())
    accounts = {name: parse_account(name, raw) for name, raw in data.get("accounts", {}).items()}
    workspaces = [parse_workspace(name, raw, accounts)
                  for name, raw in data.get("workspaces", {}).items()]
    if not workspaces:
        raise ValueError(f"{path}: add at least one [workspaces.NAME] with an account")
    return workspaces


def choose(workspaces: list[Workspace], name: str | None) -> Workspace:
    """The named workspace, or the only one. Raise ValueError otherwise."""
    by_name = {w.name: w for w in workspaces}
    if name in by_name:
        return by_name[name]
    if not name and len(workspaces) == 1:
        return workspaces[0]
    problem = f"No workspace {name!r}." if name else "Choose a workspace with --workspace."
    raise ValueError(f"{problem} Known: {', '.join(by_name)}")
