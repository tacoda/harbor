"""Settings, read from ~/.config/harbor/config.toml. Every key is optional.

The file never holds a secret: `token_env` names the env var with the Boat API
key. `git` names a gitconfig profile file: its user.name and user.email go onto
every sandbox, and its `-i` SSH key is the key for `ssh` into a sandbox. `env`
names local env vars to copy onto every sandbox. `snapshot` names the saved
snapshot new agents start from, and `base` is the shell script that builds it
(with `harbor base`), so a new agent starts with your tools already installed.
"""

import json
import os
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from harbor.boat import Boat
from harbor.core import REPO, GitIdentity
from harbor.local import DEFAULT_KEY, git_identity, list_repos, profile_key

CONFIG_PATH = Path(os.getenv("HARBOR_CONFIG", "~/.config/harbor/config.toml")).expanduser()
KEYS = {"token_env", "base_url", "git", "repo_owners", "gh_user", "ssh_key", "auto_stop_minutes",
        "env", "snapshot", "base", "live_events", "repo", "default_provider", "default_model",
        "gh_config", "provider_choices"}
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
    gh_config: str | None = None  # a separate GH_CONFIG_DIR for gh, e.g. ~/.config/gh-tacoda
    ssh_key: str | None = None  # private key for ssh; the profile's -i key when unset
    auto_stop_minutes: int = 30  # an idle agent's sandbox stops after this; 0 means never
    env: tuple[str, ...] = ()  # local env var names, copied onto every sandbox (MCP credentials)
    snapshot: str = ""  # the saved snapshot new agents start from, e.g. "base"; empty starts from nothing
    base: str = ""  # shell script that builds the base image, run by `harbor base`
    live_events: bool = False  # refresh at once on Boat's webhooks, through a cloudflared tunnel
    default_provider: str = ""  # the harness a new order starts with, e.g. "prime-agent"
    default_model: str = ""  # the model a new order starts with, e.g. "deepseek-v4.1-flash:high"
    provider_choices: tuple[str, ...] = ()  # harnesses offered in the forms; empty means all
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
        return list_repos(self.repo_owners, self.gh_user, self.gh_config)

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

    def form(self) -> dict:
        """The settings as the desktop form edits them."""
        return {
            "token_env": self.token_env,
            "base_url": self.base_url or "",
            "git": self.git or "",
            "repo_owners": list(self.repo_owners),
            "gh_user": self.gh_user or "",
            "gh_config": self.gh_config or "",
            "ssh_key": self.ssh_key or "",
            "auto_stop_minutes": self.auto_stop_minutes,
            "env": list(self.env),
            "snapshot": self.snapshot,
            "base": self.base,
            "live_events": self.live_events,
            "default_provider": self.default_provider,
            "default_model": self.default_model,
            "provider_choices": list(self.provider_choices),
            "repo": [{"name": name, "setup": commands.setup, "serve": commands.serve,
                      "port": commands.port} for name, commands in sorted(self.repo.items())],
        }


def load(path: Path = CONFIG_PATH) -> Settings:
    if not path.exists():
        return Settings()
    return from_raw(tomllib.loads(path.read_text()), path)


def from_raw(raw: dict, path: Path = CONFIG_PATH) -> Settings:
    unknown = set(raw) - KEYS
    if unknown:
        raise ValueError(f"{path}: unknown keys {', '.join(sorted(unknown))}")
    return Settings(**{**raw, "repo_owners": tuple(raw.get("repo_owners", ())),
                       "env": tuple(raw.get("env", ())),
                       "provider_choices": tuple(raw.get("provider_choices", ())),
                       "repo": repo_commands(path, raw.get("repo", {}))})


def _words(value) -> list[str]:
    if isinstance(value, str):
        return [word for word in value.replace(",", " ").split() if word]
    return [str(word).strip() for word in value or () if str(word).strip()]


def _optional(value) -> str | None:
    text = str(value or "").strip()
    return text or None


def _port(value) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        port = int(value)
    except (TypeError, ValueError):
        raise ValueError("A repo's port must be a whole number.") from None
    if not 1 <= port <= 65535:
        raise ValueError("A repo's port must be between 1 and 65535.")
    return port


def save_form(values: dict, path: Path | None = None) -> Settings:
    """Validate the desktop form, write the config atomically, and return the new Settings."""
    path = path or CONFIG_PATH
    token_env = str(values.get("token_env") or "").strip() or "BOAT_API_KEY"
    try:
        minutes = int(values.get("auto_stop_minutes", 30))
    except (TypeError, ValueError):
        raise ValueError("Auto-stop must be a whole number of minutes.") from None
    if minutes < 0:
        raise ValueError("Auto-stop cannot be negative.")

    repos: dict[str, RepoCommands] = {}
    for entry in values.get("repo") or []:
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        if not REPO.fullmatch(name):
            raise ValueError(f"Repo {name!r} must look like owner/name.")
        if name in repos:
            raise ValueError(f"Repo {name} appears twice.")
        repos[name] = RepoCommands(
            setup=str(entry.get("setup") or "").strip(),
            serve=str(entry.get("serve") or "").strip(),
            port=_port(entry.get("port")),
        )

    raw = {
        "token_env": token_env,
        "auto_stop_minutes": minutes,
        "live_events": bool(values.get("live_events")),
        "repo": {name: {"setup": commands.setup, "serve": commands.serve,
                        "port": commands.port}
                 for name, commands in repos.items()},
    }
    for key in ("base_url", "git", "gh_user", "gh_config", "ssh_key", "default_provider",
                "default_model"):
        if text := _optional(values.get(key)):
            raw[key] = text
    for key in ("snapshot", "base"):
        if text := str(values.get(key) or "").strip():
            raw[key] = text
    if owners := _words(values.get("repo_owners")):
        raw["repo_owners"] = owners
    if env := _words(values.get("env")):
        raw["env"] = env
    if choices := _words(values.get("provider_choices")):
        raw["provider_choices"] = choices

    settings = from_raw(raw, path)
    if settings.git:
        settings.identity()  # a broken profile is refused before the file changes

    path.parent.mkdir(parents=True, exist_ok=True)
    text = to_toml(raw)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".harbor-",
                                     suffix=".toml", delete=False) as handle:
        temp = Path(handle.name)
        handle.write(text)
    try:
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise
    return settings


def to_toml(raw: dict) -> str:
    """The known settings as TOML. The desktop app writes this; comments are not kept."""
    lines = ["# Harbor settings. Written by the desktop app.", ""]
    order = ("token_env", "base_url", "git", "repo_owners", "gh_user", "gh_config",
             "ssh_key", "auto_stop_minutes", "env", "snapshot", "base", "live_events",
             "default_provider", "default_model", "provider_choices")
    for key in order:
        if key not in raw:
            continue
        value = raw[key]
        if key == "token_env" or key == "auto_stop_minutes" or key == "live_events":
            lines.append(f"{key} = {_toml(value)}")
        elif key in ("repo_owners", "env", "provider_choices"):
            lines.append(f"{key} = {_toml(list(value))}")
        elif value:
            lines.append(f"{key} = {_toml(str(value))}")
    for name, table in raw.get("repo", {}).items():
        lines.append("")
        lines.append(f"[repo.{json.dumps(name)}]")
        for key in ("setup", "serve", "port"):
            value = table.get(key)
            if value not in (None, "", 0):
                lines.append(f"{key} = {_toml(value)}")
    return "\n".join(lines).rstrip() + "\n"


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    return json.dumps(str(value))


def repo_commands(path: Path, tables: dict) -> dict[str, RepoCommands]:
    """`[repo."owner/name"]` tables: setup, serve, and port."""
    for name, table in tables.items():
        unknown = set(table) - REPO_KEYS
        if unknown:
            raise ValueError(f"{path}: repo {name}: unknown keys {', '.join(sorted(unknown))}")
    return {name: RepoCommands(**table) for name, table in tables.items()}
