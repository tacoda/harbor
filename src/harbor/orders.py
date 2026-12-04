"""Turn command-line flags and TOML order files into Orders.

Every input becomes a plain dict (a spec) first. Flags are defaults, and each
`[[order]]` in a file overrides them. `env` and `files` merge key by key.
There is no default provider: every order names one. The backend of the
order's workspace checks the provider before anything runs.
"""

import os
import tomllib
from pathlib import Path

from harbor.core import Order, parse_repo

KEYS = {"prompt", "prompt_file", "repo", "sandbox", "workspace", "provider", "model", "name",
        "snapshot", "env", "files"}
NEW_SANDBOX_ONLY = ("name", "snapshot", "env", "files")


def parse_env(pairs: list[str]) -> dict[str, str]:
    """`KEY=VALUE`, or a bare `KEY` to copy it from your own environment."""
    env = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep:
            if key not in os.environ:
                raise ValueError(f"--env {key}: not set in your environment")
            value = os.environ[key]
        env[key] = value
    return env


def parse_put(pairs: list[str]) -> dict[str, str]:
    """`REMOTE=LOCAL`: copy a local file to a path on the sandbox."""
    files = {}
    for pair in pairs:
        remote, sep, local = pair.partition("=")
        if not all((sep, remote, local)):
            raise ValueError(f"--put {pair!r}: use REMOTE=LOCAL")
        files[remote] = str(Path(local).expanduser().resolve())
    return files


def resolve(path: str, base: Path) -> Path:
    local = Path(path).expanduser()
    return local if local.is_absolute() else base / local


def merge(defaults: dict, spec: dict) -> dict:
    return {**defaults, **spec,
            "env": {**defaults.get("env", {}), **spec.get("env", {})},
            "files": {**defaults.get("files", {}), **spec.get("files", {})}}


def check_keys(spec: dict) -> None:
    unknown = set(spec) - KEYS
    if unknown:
        raise ValueError(f"unknown order keys: {', '.join(sorted(unknown))}")


def check_target(spec: dict) -> None:
    """An existing sandbox already has its name, env, and disk."""
    if spec.get("sandbox"):
        clash = [key for key in NEW_SANDBOX_ONLY if spec.get(key)]
        if clash:
            raise ValueError(f"{', '.join(clash)} only apply to a new sandbox, not --sandbox")


def spec_prompt(spec: dict, base: Path) -> str:
    prompt = spec.get("prompt", "")
    if spec.get("prompt_file"):
        prompt = resolve(spec["prompt_file"], base).read_text()
    if not prompt.strip():
        raise ValueError("an order needs a prompt or a prompt_file")
    return prompt


def spec_provider(spec: dict) -> str:
    provider = spec.get("provider")
    if not provider:
        raise ValueError("an order needs a provider (--provider, or provider = ... in the file)")
    return provider


def build(spec: dict, base: Path) -> Order:
    """Check one spec and read its files. Fails before any sandbox exists."""
    check_keys(spec)
    check_target(spec)
    prompt = spec_prompt(spec, base)
    provider = spec_provider(spec)
    files = {remote: resolve(local, base).read_bytes() for remote, local in spec["files"].items()}
    return Order(prompt=prompt.strip(), provider=provider, model=spec.get("model", ""),
                 repo=parse_repo(spec["repo"]) if spec.get("repo") else "",
                 sandbox=spec.get("sandbox", ""), workspace=spec.get("workspace", ""),
                 name=spec.get("name", ""), snapshot=spec.get("snapshot", ""),
                 env={k: str(v) for k, v in spec["env"].items()}, files=files)


def load_orders(path: Path, defaults: dict) -> list[Order]:
    specs = tomllib.loads(path.read_text()).get("order")
    if not specs:
        raise ValueError(f"{path}: no [[order]] tables")
    return [build(merge(defaults, spec), path.parent) for spec in specs]


def read_prompt(text: str | None, prompt_file: str | None, stdin) -> str:
    if prompt_file:
        return Path(prompt_file).expanduser().read_text()
    if text == "-":
        return stdin.read()
    return text or ""


def from_args(args, stdin) -> list[Order]:
    flags = {"prompt": read_prompt(args.prompt, args.prompt_file, stdin), "repo": args.repo,
             "sandbox": args.sandbox, "workspace": args.workspace,
             "provider": args.provider, "model": args.model, "name": args.name,
             "snapshot": args.snapshot}
    defaults = {key: value for key, value in flags.items() if value}
    defaults |= {"env": parse_env(args.env), "files": parse_put(args.put)}
    if args.orders:
        return load_orders(Path(args.orders), defaults)
    return [build(defaults, Path.cwd())]
