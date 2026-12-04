"""`harbor` opens the TUI. `harbor dispatch` starts agents without it."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TextIO

from harbor.boat import Boat
from harbor.config import load
from harbor.core import Order
from harbor.orders import from_args

MAX_PARALLEL = 8

EXAMPLES = """examples:
  harbor dispatch --repo tacoda/harbor --sandbox web --provider codex --model gpt-5 "fix the test"
  gh issue view 42 | harbor dispatch --repo tacoda/harbor -
  harbor dispatch --orders sprint.toml --provider codex --env GH_TOKEN
"""


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="harbor", description="One-key terminal UI for Boat sandboxes and their agents.",
        epilog="Config: ~/.config/harbor/config.toml (optional). "
               "The Boat API key comes from BOAT_API_KEY.")
    sub = root.add_subparsers(dest="command")
    d = sub.add_parser("dispatch", help="start agents without the TUI",
                       epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    d.add_argument("prompt", nargs="?", help='the task, or "-" to read it from stdin')
    d.add_argument("--prompt-file", metavar="PATH", help="read the task from a file")
    d.add_argument("--repo", help="owner/name or GitHub URL, cloned to ~/name")
    d.add_argument("--sandbox", help="existing sandbox id or name (default: create a new one)")
    d.add_argument("--provider", help="required harness: claude, codex, pi, opencode, ...")
    d.add_argument("--model", help="model id (default: the harness default)")
    d.add_argument("--name", help="sandbox name")
    d.add_argument("--snapshot", help="saved snapshot name, id, or share code to start from")
    d.add_argument("--env", action="append", default=[], metavar="KEY[=VALUE]",
                   help="set a sandbox env var; a bare KEY copies yours (repeatable)")
    d.add_argument("--put", action="append", default=[], metavar="REMOTE=LOCAL",
                   help="copy a local file onto the sandbox (repeatable)")
    d.add_argument("--orders", metavar="FILE.toml",
                   help="dispatch every [[order]] in the file; flags become defaults")
    return root


def label(order: Order) -> str:
    return order.name or order.repo or order.prompt.splitlines()[0][:40]


def attempt(boat: Boat, order: Order) -> tuple[bool, str]:
    try:
        sandbox_id, agent_id = boat.dispatch(order)
        return True, f"ok    {sandbox_id}  agent {agent_id}  {label(order)}"
    except Exception as error:  # noqa: BLE001 - one failed order must not stop the others
        return False, f"FAIL  {label(order)}: {str(error)[:300]}"


@dataclass
class Streams:
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)


def dispatch(args, connect, io: Streams | None = None) -> int:
    """Read every order, let Boat check each one, then run them in parallel."""
    io = io or Streams()
    try:
        orders = from_args(args, io.stdin)
        boat = connect()
        for order in orders:
            boat.check(order)
    except (ValueError, OSError) as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    print(f"Dispatching {len(orders)} order(s)…", file=io.err)
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(orders))) as pool:
        results = list(pool.map(lambda order: attempt(boat, order), orders))
    for _, line in results:
        print(line, file=io.out)
    return 0 if all(ok for ok, _ in results) else 1


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    try:
        settings = load()
    except (ValueError, OSError) as error:
        sys.exit(f"harbor: {error}")
    if args.command == "dispatch":
        sys.exit(dispatch(args, settings.connect))
    try:
        boat = settings.connect()
    except ValueError as error:
        sys.exit(f"harbor: {error}")

    from harbor.app import Harbor

    Harbor(boat, settings).run()
