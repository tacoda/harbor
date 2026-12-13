"""`harbor` opens the TUI. The subcommands do the same work from the shell: start agents,
list them, prompt, steer, interrupt, read their results, delete them, and save a base."""

import argparse
import asyncio
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import partial
from typing import TextIO

from harbor.base import BaseBuild
from harbor.commands import dispatch
from harbor.config import Settings, load
from harbor.core import Order, error_text
from harbor.orders import from_args

MAX_PARALLEL = 8

EXAMPLES = """examples:
  harbor agent --repo tacoda/harbor --provider codex --model gpt-5 "fix the test"
  gh issue view 42 | harbor agent --repo tacoda/harbor --provider claude -
  harbor agent --orders orders.toml --provider codex
"""


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="harbor", description="One-key terminal UI for Boat sandboxes and their agents.",
        epilog="Config: ~/.config/harbor/config.toml (optional). "
               "The Boat API key comes from BOAT_API_KEY.")
    sub = root.add_subparsers(dest="command")
    a = sub.add_parser("agent", help="start agents, each with its own sandbox, without the TUI",
                       epilog=EXAMPLES, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("prompt", nargs="?", help='the task, or "-" to read it from stdin')
    a.add_argument("--prompt-file", metavar="PATH", help="read the task from a file")
    a.add_argument("--repo", help="owner/name or GitHub URL, cloned to ~/name")
    a.add_argument("--provider", help="harness: claude, codex, prime-agent, ... "
                                     "(default: default_provider in the config)")
    a.add_argument("--model", help="model id (default: default_model in the config, "
                                   "else the harness default)")
    a.add_argument("--snapshot", metavar="NAME",
                   help="start each sandbox from this saved snapshot (default: snapshot in the "
                        "config)")
    a.add_argument("--orders", metavar="FILE.toml",
                   help="start an agent for every [[order]] in the file; flags become defaults")
    sub.add_parser("base", help="build the base image: a fresh sandbox runs the config's base "
                                "script, then the snapshot replaces the old one")
    sub.add_parser("gui", help="open the desktop app (needs the gui extra)")
    orders = sub.add_parser("orders", help="list, run, or daemonize the managed order list")
    orders_sub = orders.add_subparsers(dest="orders_command")
    orders_sub.add_parser("list", help="every order, its schedule, and its last status")
    run = orders_sub.add_parser("run", help="run an order, or the due orders when none is named")
    run.add_argument("name", nargs="?", help="one order by name; default: every due order")
    run.add_argument("--all", action="store_true", help="run every enabled order in dependency order")
    orders_sub.add_parser("daemon", help="run due orders in the background (one scheduler per machine)")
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
    sub.add_parser("interrupt", help="stop an agent's running turn").add_argument("agent")
    r = sub.add_parser("results", help="an agent's newest reply")
    r.add_argument("agent")
    r.add_argument("--all", action="store_true", help="every reply, newest first")
    d = sub.add_parser("delete", help="delete an agent and its sandbox (logs are saved first)")
    d.add_argument("agent")
    d.add_argument("--yes", action="store_true", help="don't ask first")


def label(order: Order) -> str:
    return order.repo or order.prompt.splitlines()[0][:40]


def attempt(start, order: Order) -> tuple[bool, str]:
    try:
        boat_id, agent_id = start(order)
        return True, f"ok    {boat_id}  agent {agent_id}  {label(order)}"
    except Exception as error:  # noqa: BLE001 - one failed order must not stop the others
        return False, f"FAIL  {label(order)}: {error_text(error)}"


@dataclass
class Streams:
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    stdin: TextIO = field(default_factory=lambda: sys.stdin)


def prepare(orders: list[Order], settings: Settings) -> list[Order]:
    """Each order with its repo's setup command."""
    return [replace(order, setup=settings.commands_for(order.repo).setup) for order in orders]


def start_agents(args, connect, io: Streams | None = None, settings: Settings | None = None) -> int:
    """Read every order, let Boat check each one, then run them in parallel."""
    io, settings = io or Streams(), settings or Settings()
    args.provider = args.provider or settings.default_provider or None
    args.model = args.model or settings.default_model or None
    try:
        orders = from_args(args, io.stdin)
        # A flag sets the snapshot for every order; an order's own key wins; the config
        # names the default when neither says one.
        orders = [replace(order, snapshot=order.snapshot or settings.snapshot)
                  for order in orders]
        orders = prepare(orders, settings)
        env = settings.env_values()
        boat = connect()
        for order in orders:
            boat.check(order)
    except (ValueError, OSError) as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    print(f"Starting {len(orders)} agent(s)…", file=io.err)
    with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(orders))) as pool:
        start = partial(boat.start_agent, auto_stop_seconds=settings.auto_stop_seconds, env=env)
        results = list(pool.map(lambda order: attempt(start, order), orders))
    for _, line in results:
        print(line, file=io.out)
    return 0 if all(ok for ok, _ in results) else 1


def build_base(connect, settings: Settings, io: Streams | None = None) -> int:
    """`harbor base`: a fresh sandbox runs the base script, then the snapshot is replaced."""
    io = io or Streams()
    build = None
    try:
        boat = connect()
        build = BaseBuild(boat, settings)
        snapshot = build.run(lambda text: print(f"harbor: {text}", file=io.err, flush=True))
    except (ValueError, OSError, RuntimeError, TimeoutError) as error:
        print(f"harbor: {error}", file=io.err)
        if build and build.sandbox_id:
            print("harbor: the builder sandbox is still up; delete it from the TUI",
                  file=io.err)
        return 1
    print(f"{snapshot.name} is ready. New agents start from it.", file=io.out)
    return 0


def main(argv: list[str] | None = None) -> None:
    args = parser().parse_args(argv)
    try:
        settings = load()
    except (ValueError, OSError) as error:
        sys.exit(f"harbor: {error}")
    if args.command == "agent":
        sys.exit(start_agents(args, settings.connect, settings=settings))
    if args.command == "base":
        sys.exit(build_base(settings.connect, settings))
    if args.command == "orders":
        from harbor.order_cli import orders_command
        sys.exit(orders_command(args, settings, Streams()))
    try:
        boat = settings.connect()
    except ValueError as error:
        sys.exit(f"harbor: {error}")
    if args.command == "gui":
        try:
            from harbor.gui.main import run_gui
        except ImportError:
            sys.exit("harbor: the desktop app needs PySide6. "
                     "Install it with: uv tool install 'harbor-tui[gui]'")
        sys.exit(run_gui(settings, boat, exit_process=True))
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
