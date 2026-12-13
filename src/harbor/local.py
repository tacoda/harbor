"""Things Harbor reads from your own machine: git profiles, gh repos, and SSH.

Nothing here sends a private key anywhere. SSH authorizes your public key on the
box and pins the host key the backend reports, so the first connection is
checked too.
"""

import os
import shlex
import subprocess
from pathlib import Path

from harbor.core import GitIdentity, SshTarget

DEFAULT_KEY = "~/.ssh/id_ed25519"
KNOWN_HOSTS = Path("~/.config/harbor/known_hosts").expanduser()
REPO_LIMIT = "500"
KEY_TYPES = ("ssh-", "ecdsa-", "sk-")


def git_value(profile: str, key: str) -> str:
    """One value from a gitconfig file, or "" when it is not set."""
    path = str(Path(profile).expanduser())
    result = subprocess.run(["git", "config", "-f", path, "--get", key],
                            capture_output=True, text=True, check=False)  # unset key exits 1
    return result.stdout.strip()


def git_identity(profile: str) -> GitIdentity:
    name, email = git_value(profile, "user.name"), git_value(profile, "user.email")
    if not (name and email):
        raise ValueError(f"{profile}: needs user.name and user.email")
    return GitIdentity(name=name, email=email)


def profile_key(profile: str | None) -> str | None:
    """The `-i` key in the profile's core.sshCommand, if there is one."""
    words = shlex.split(git_value(profile, "core.sshCommand")) if profile else []
    return words[words.index("-i") + 1] if "-i" in words[:-1] else None


def gh_env(gh_user: str | None, gh_config: str | None = None) -> dict[str, str]:
    """Env for gh: an optional separate profile, and an optional account within it."""
    env = dict(os.environ)
    profile = str(Path(gh_config).expanduser()) if gh_config else ""
    if profile:
        env["GH_CONFIG_DIR"] = profile
        # An env token would shadow the profile's account.
        env.pop("GH_TOKEN", None)
        env.pop("GITHUB_TOKEN", None)
    if gh_user:
        try:
            token = subprocess.run(["gh", "auth", "token", "--user", gh_user],
                                   capture_output=True, text=True, check=True, timeout=20,
                                   env=env)
        except (subprocess.CalledProcessError, FileNotFoundError) as error:
            hint = (f"Run `env -u GITHUB_TOKEN -u GH_TOKEN GH_CONFIG_DIR={profile} "
                    f"gh auth login` for {gh_user}, or clear gh_user and gh_config in "
                    "Settings to use the active gh account."
                    if profile else
                    f"Run `env -u GITHUB_TOKEN -u GH_TOKEN gh auth login` for {gh_user}, "
                    "or clear gh_user in Settings to use the active gh account.")
            shadow = [name for name in ("GH_TOKEN", "GITHUB_TOKEN") if os.environ.get(name)]
            extra = (f" Your environment also sets {', '.join(shadow)}; it can shadow a "
                     "profile, so unset it or make it belong to that account.") if shadow else ""
            raise ValueError(f"gh has no token for {gh_user}. {hint}{extra}") from error
        env["GH_TOKEN"] = token.stdout.strip()
    return env


def list_repos(owners: tuple[str, ...], gh_user: str | None = None,
               gh_config: str | None = None) -> list[str]:
    """`owner/name` for every repo gh can see under each owner (yours if none)."""
    env = gh_env(gh_user, gh_config)
    found: set[str] = set()
    for owner in owners or ("",):
        command = ["gh", "repo", "list", *([owner] if owner else []), "--limit", REPO_LIMIT,
                   "--json", "nameWithOwner", "-q", ".[].nameWithOwner"]
        result = subprocess.run(command, check=False, capture_output=True, text=True,
                                env=env, timeout=20)
        if getattr(result, "returncode", 0) != 0:
            detail = (result.stderr or result.stdout or "").strip()
            raise ValueError(f"gh repo list failed: {detail or 'check `gh auth status`'}")
        found.update(result.stdout.split())
    return sorted(found)


def public_key(key: str) -> str:
    return Path(key + ".pub").expanduser().read_text().strip()


def host_entry(target: SshTarget) -> str | None:
    """A known_hosts line for the target, or None when the backend gave no host key."""
    words = (target.host_key or "").split()
    start = next((i for i, w in enumerate(words) if w.startswith(KEY_TYPES)), None)
    if start is None or start + 1 >= len(words):
        return None
    host = target.host if target.port == 22 else f"[{target.host}]:{target.port}"
    return f"{host} {words[start]} {words[start + 1]}"


def pin(target: SshTarget, known_hosts: Path = KNOWN_HOSTS) -> bool:
    """Write the host key to Harbor's own known_hosts. Return False if there is none."""
    entry = host_entry(target)
    if not entry:
        return False
    host = entry.split()[0]
    lines = known_hosts.read_text().splitlines() if known_hosts.exists() else []
    kept = [line for line in lines if line.split(" ", 1)[0] != host]
    known_hosts.parent.mkdir(parents=True, exist_ok=True)
    known_hosts.write_text("\n".join([*kept, entry]) + "\n")
    return True


def ssh_command(target: SshTarget, key: str, pinned: bool,
                known_hosts: Path = KNOWN_HOSTS) -> list[str]:
    # ponytail: without a pinned key, fall back to trust-on-first-use (accept-new).
    checking = "yes" if pinned else "accept-new"
    return ["ssh", "-i", str(Path(key).expanduser()), "-p", str(target.port),
            "-o", "IdentitiesOnly=yes", "-o", f"UserKnownHostsFile={known_hosts}",
            "-o", f"StrictHostKeyChecking={checking}", f"{target.user}@{target.host}"]
