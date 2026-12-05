"""`harbor` opens the TUI. The subcommands do the same work from the shell: start agents,
list them, prompt, steer, interrupt, read their results, delete them, and save a base."""

import argparse
import asyncio
import getpass
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from typing import TextIO

from harbor.boat import Boat
from harbor.commands import dispatch
from harbor.config import CONFIG_PATH, Settings, init, load
from harbor.core import Order, error_text
from harbor.orders import from_args

MAX_PARALLEL = 8

EXAMPLES = """examples:
  harbor agent --repo tacoda/harbor --provider codex --model gpt-5 "fix the test"
  gh issue view 42 | harbor agent --repo tacoda/harbor --provider claude -
  harbor agent --orders sprint.toml --provider codex
"""


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="harbor", description="One-key terminal UI for Boat sandboxes and their agents.",
        epilog="Config: ~/.config/harbor/config.toml (optional). "
               "The Boat API key comes from its api_key, or BOAT_API_KEY.")
    sub = root.add_subparsers(dest="command")
    sub.add_parser("init", help=f"write {CONFIG_PATH} with your Boat API key")
    a = sub.add_parser("agent", help="start agents, each with its own sandbox, without the TUI",
                       epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("prompt", nargs="?", help='the task, or "-" to read it from stdin')
    a.add_argument("--prompt-file", metavar="PATH", help="read the task from a file")
    a.add_argument("--repo", help="owner/name or GitHub URL, cloned to ~/name")
    a.add_argument("--provider", help="required harness: claude, codex, pi, opencode, ...")
    a.add_argument("--model", help="model id (default: the harness default)")
    a.add_argument("--snapshot", help="start each sandbox from this saved snapshot "
                                      "(default: snapshot in the config)")
    a.add_argument("--orders", metavar="FILE.toml",
                   help="start an agent for every [[order]] in the file; flags become defaults")
    manage(sub)
    return root


def manage(sub) -> None:
    """The commands that act on running agents, named by sandbox name, id, or prefix."""
    sub.add_parser("agents", help="list agents and what each is doing")
    for name, does in (("prompt", "send an agent a prompt (resumes a stopped sandbox)"),
                       ("steer", "steer an agent's running turn")):
        p = sub.add_parser(name, help=does)
        p.add_argument("agent", help="sandbox name, id, or a unique prefix")
        p.add_argument("text", help='what to say, or "-" to read it from stdin')
    for name, does in (("interrupt", "stop an agent's running turn"),
                       ("snapshot", "save an agent's sandbox as the new base")):
        sub.add_parser(name, help=does).add_argument("agent")
    r = sub.add_parser("results", help="an agent's newest reply")
    r.add_argument("agent")
    r.add_argument("--all", action="store_true", help="every reply, newest first")
    d = sub.add_parser("delete", help="delete an agent and its sandbox (logs are saved first)")
    d.add_argument("agent")
    d.add_argument("--yes", action="store_true", help="don't ask first")


def label(order: Order) -> str:
    return order.repo or order.prompt.splitlines()[0][:40]


def attempt(boat: Boat, order: Order, auto_stop: int | None) -> tuple[bool, str]:
    try:
        boat_id, agent_id = boat.start_agent(order, auto_stop)
        return True, f"ok    {boat_id}  agent {agent_id}  {label(order)}"
    except Exception as error:  # noqa: BLE001 - one failed order must not stop the others
        return False, f"FAIL  {label(order)}: {error_text(error)}"


@dataclass
class Streams:
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)


def prepare(orders: list[Order], settings: Settings, boat: Boat) -> list[Order]:
    """Each order with its repo's setup command, starting from the latest base unless it
    names another snapshot."""
    base = settings.base_for([s.name for s in boat.snapshots() if s.status == "ready"])
    return [replace(order, setup=settings.commands_for(order.repo).setup,
                    snapshot=order.snapshot or base) for order in orders]


def start_agents(args, connect, io: Streams | None = None, settings: Settings | None = None) -> int:
    """Read every order, let Boat check each one, then run them in parallel."""
    io, settings = io or Streams(), settings or Settings()
    auto_stop = settings.auto_stop_seconds
    try:
        orders = from_args(args, io.stdin)
        boat = connect()
        orders = prepare(orders, settings, boat)
        for order in orders:
            boat.check(order)
    except (ValueError, OSError) as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    print(f"Starting {len(orders)} agent(s)…", file=io.err)
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(orders))) as pool:
        results = list(pool.map(lambda order: attempt(boat, order, auto_stop), orders))
    for _, line in results:
        print(line, file=io.out)
    return 0 if all(ok for ok, _ in results) else 1


def write_config(path=CONFIG_PATH, ask=getpass.getpass, err: TextIO = sys.stderr) -> int:
    """Ask for the Boat API key without echoing it, then write a private config."""
    if path.exists():
        print(f"harbor: {path} already exists; edit it instead", file=err)
        return 1
    key = ask("Boat API key (https://boat.dev/dashboard?tab=api-keys): ").strip()
    if not key:
        print("harbor: no key given; nothing written", file=err)
        return 1
    init(path, key)
    print(f"Wrote {path} (only you can read it).", file=err)
    return 0


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    if args.command == "init":
        sys.exit(write_config())
    try:
        settings = load()
    except (ValueError, OSError) as error:
        sys.exit(f"harbor: {error}")
    if args.command == "agent":
        sys.exit(start_agents(args, settings.connect, settings=settings))
    try:
        boat = settings.connect()
    except ValueError as error:
        sys.exit(f"harbor: {error}")
    if args.command:
        sys.exit(dispatch(args, boat, settings, Streams()))

    from harbor.app import Harbor

    run_tui(Harbor(boat, settings))


def run_tui(app, exit_process=os._exit) -> None:
    """Run the app, then end the process without waiting on background threads.

    Harbor's threads only read from Boat (a stream waits up to a minute for its
    next frame), so nothing is lost by not joining them. Waiting is what made
    quitting hang: asyncio.run joins its executor, then Python joins it again.
    The terminal is already restored when run_async returns.
    """
    loop = asyncio.new_event_loop()
    try:
        loop.run_until_complete(app.run_async())
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        exit_process(app.return_code or 0)
