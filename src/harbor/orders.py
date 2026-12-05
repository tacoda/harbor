"""Turn command-line flags and TOML order files into Orders.

Every input becomes a plain dict (a spec) first. Flags are defaults, and each
`[[order]]` in a file overrides them. Every order names a provider; there is no
default. Boat checks the provider before anything runs.
"""

import tomllib
from pathlib import Path

from harbor.core import Order, parse_repo, snapshot_name_problem

KEYS = {"prompt", "prompt_file", "repo", "provider", "model", "snapshot", "environment"}


def resolve(path: str, base: Path) -> Path:
    local = Path(path).expanduser()
    return local if local.is_absolute() else base / local


def check_keys(spec: dict) -> None:
    unknown = set(spec) - KEYS
    if unknown:
        raise ValueError(f"unknown order keys: {', '.join(sorted(unknown))}")


def spec_prompt(spec: dict, base: Path) -> str:
    prompt = spec.get("prompt", "")
    if spec.get("prompt_file"):
        prompt = resolve(spec["prompt_file"], base).read_text()
    if not prompt.strip():
        raise ValueError("an order needs a prompt or a prompt_file")
    return prompt


def required(spec: dict, key: str) -> str:
    if not spec.get(key):
        raise ValueError(f"an order needs a {key} (--{key}, or {key} = ... in the file)")
    return spec[key]


def spec_snapshot(spec: dict) -> str:
    name = spec.get("snapshot", "")
    if name and (problem := snapshot_name_problem(name)):
        raise ValueError(problem)
    return name


def build(spec: dict, base: Path) -> Order:
    """Check one spec. Fails before any agent starts."""
    check_keys(spec)
    return Order(prompt=spec_prompt(spec, base).strip(), provider=required(spec, "provider"),
                 model=spec.get("model", ""),
                 repo=parse_repo(spec["repo"]) if spec.get("repo") else "",
                 snapshot=spec_snapshot(spec), environment=spec.get("environment", ""))


def load_orders(path: Path, defaults: dict) -> list[Order]:
    specs = tomllib.loads(path.read_text()).get("order")
    if not specs:
        raise ValueError(f"{path}: no [[order]] tables")
    return [build({**defaults, **spec}, path.parent) for spec in specs]


def read_prompt(text: str | None, prompt_file: str | None, stdin) -> str:
    if prompt_file:
        return Path(prompt_file).expanduser().read_text()
    if text == "-":
        return stdin.read()
    return text or ""


def from_args(args, stdin) -> list[Order]:
    flags = {"prompt": read_prompt(args.prompt, args.prompt_file, stdin), "repo": args.repo,
             "provider": args.provider, "model": args.model, "snapshot": args.snapshot,
             "environment": args.environment}
    defaults = {key: value for key, value in flags.items() if value}
    if args.orders:
        return load_orders(Path(args.orders), defaults)
    return [build(defaults, Path.cwd())]
