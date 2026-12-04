"""`harbor` opens the TUI. `harbor dispatch` starts agents without it."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import TextIO

from harbor.config import Workspace, choose, load
from harbor.core import Backend, Order
from harbor.orders import from_args

MAX_PARALLEL = 8

EXAMPLES = """examples:
  harbor dispatch --repo tacoda/harbor --sandbox web --provider codex --model gpt-5 "fix the test"
  gh issue view 42 | harbor dispatch --repo tacoda/harbor -
  harbor dispatch --workspace app --orders sprint.toml --provider codex --env GH_TOKEN
"""


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="harbor", description="One-key terminal UI for Boat sandboxes and their agents.",
        epilog="Config: ~/.config/harbor/config.toml (accounts and workspaces). "
               "Without it: one Boat workspace using BOAT_API_KEY.")
    sub = root.add_subparsers(dest="command")
    d = sub.add_parser("dispatch", help="start agents without the TUI",
                       epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    d.add_argument("prompt", nargs="?", help='the task, or "-" to read it from stdin')
    d.add_argument("--prompt-file", metavar="PATH", help="read the task from a file")
    d.add_argument("--repo", help="owner/name or GitHub URL, cloned to ~/name")
    d.add_argument("--workspace", help="workspace to run in (needed when you have several)")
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


def attempt(backend: Backend, order: Order) -> tuple[bool, str]:
    try:
        sandbox_id, agent_id = backend.dispatch(order)
        return True, f"ok    {sandbox_id}  agent {agent_id}  {label(order)}"
    except Exception as error:  # noqa: BLE001 - one failed order must not stop the others
        return False, f"FAIL  {label(order)}: {str(error)[:300]}"


@dataclass
class Streams:
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)


def route(orders: list[Order], workspaces: list[Workspace]) -> list[tuple[Backend, Order]]:
    """Match each order to its workspace's backend and let that backend check it."""
    backends: dict[str, Backend] = {}
    routes = []
    for order in orders:
        workspace = choose(workspaces, order.workspace or None)
        if workspace.name not in backends:
            backends[workspace.name] = workspace.connect()
        backends[workspace.name].check(order)
        routes.append((backends[workspace.name], order))
    return routes


def dispatch(args, workspaces: list[Workspace], io: Streams | None = None) -> int:
    io = io or Streams()
    try:
        routes = route(from_args(args, io.stdin), workspaces)
    except (ValueError, OSError) as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    print(f"Dispatching {len(routes)} order(s)…", file=io.err)
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(routes))) as pool:
        results = list(pool.map(lambda pair: attempt(*pair), routes))
    for _, line in results:
        print(line, file=io.out)
    return 0 if all(ok for ok, _ in results) else 1


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    try:
        workspaces = load()
    except (ValueError, OSError) as error:
        sys.exit(f"harbor: {error}")
    if args.command == "dispatch":
        sys.exit(dispatch(args, workspaces))

    from harbor.app import Harbor, Space

    Harbor([Space.of(w) for w in workspaces]).run()
