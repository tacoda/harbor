"""What the TUI does to an agent, from the shell.

Agents run in the cloud either way: these commands start nothing locally and
leave nothing running when they end. An agent is named by its sandbox name, its
sandbox id, or a unique prefix of the name.
"""

from dataclasses import replace
from datetime import UTC, datetime

from harbor.core import error_text
from harbor.dashboard import result_rows, status
from harbor.logs import LOGS, save_logs
from harbor.view import Pick


def fleet(boat) -> list[Pick]:
    """Every sandbox with its agent, and the replies of each agent whose turn is over."""
    picks = []
    for box in boat.boxes():
        agent = boat.agent_of(box)
        if agent and not agent.running:
            agent = replace(agent, results=tuple(boat.results(box.id, agent.id)))
        picks.append(Pick(box, agent))
    return picks


def find(picks: list[Pick], name: str) -> Pick:
    """The one agent this name means: exact name or id first, then a unique prefix."""
    exact = [p for p in picks if name in (p.box.name, p.box.id)]
    found = exact or [p for p in picks if p.box.name.startswith(name)]
    if not found:
        raise ValueError(f"no agent matches {name}")
    if len(found) > 1:
        raise ValueError(f"{name} matches {', '.join(p.box.name for p in found)}")
    return found[0]


def line(pick: Pick, now: datetime) -> str:
    """`? needs you, stopped  claude  agent-bump-textual  bump textual  tacoda/harbor`"""
    harness = (pick.agent.harness if pick.agent else None) or "-"
    task = pick.agent.preview if pick.agent else ""
    repo = pick.box.labels.get("harbor/repo", "")
    parts = [status(pick, now).plain.ljust(22), harness.ljust(8), pick.box.name, task, repo]
    return "  ".join(part for part in parts if part).rstrip()


def agents(boat, args, io) -> int:
    now = datetime.now(UTC)
    rows = [line(pick, now) for pick in fleet(boat)]
    print("\n".join(rows) or "No agents. Start one with harbor agent.", file=io.out)
    return 0


def text_of(args, io) -> str:
    return io.stdin.read().strip() if args.text == "-" else args.text


def prompt(boat, args, io) -> int:
    pick = with_agent(find(fleet(boat), args.agent))
    boat.wake(pick.box.id)  # a stopped sandbox resumes first
    boat.prompt(pick.box.id, pick.agent, text_of(args, io))
    print(f"Prompt sent to {pick.box.name}.", file=io.out)
    return 0


def steer(boat, args, io) -> int:
    pick = working(find(fleet(boat), args.agent))
    boat.steer(pick.box.id, pick.agent.id, text_of(args, io))
    print(f"Steered {pick.box.name}.", file=io.out)
    return 0


def interrupt(boat, args, io) -> int:
    pick = working(find(fleet(boat), args.agent))
    boat.interrupt(pick.box.id, pick.agent.id)
    print(f"Interrupted {pick.box.name}.", file=io.out)
    return 0


def results(boat, args, io) -> int:
    rows = result_rows(with_agent(find(fleet(boat), args.agent)))  # newest first
    replies = [text for _, text in rows]
    shown = replies if args.all else replies[:1]
    print("\n\n---\n\n".join(shown) or "No results yet.", file=io.out)
    return 0


def delete(boat, args, io) -> int:
    pick = find(fleet(boat), args.agent)
    if not (args.yes or confirmed(f"Delete {pick.box.name} and its sandbox for good?", io)):
        print(f"Kept {pick.box.name}.", file=io.err)
        return 1
    if pick.agent:
        save_logs(boat, pick, LOGS)
    boat.delete(pick.box.id)
    print(f"Deleted {pick.box.name}. Its logs are in {LOGS / pick.box.name}", file=io.out)
    return 0


def snapshot(boat, args, io, settings) -> int:
    pick = find(fleet(boat), args.agent)
    name = settings.snapshot
    print(f"Saving {pick.box.name} as the new {name}. This can take minutes…", file=io.err)
    boat.save_snapshot(pick.box.id, name)
    saved = boat.wait_snapshot(name)
    if saved.status != "ready":
        print(f"{name} failed: {saved.error}", file=io.err)
        return 1
    print(f"{name} is ready. New agents start from it.", file=io.out)
    return 0


def confirmed(question: str, io) -> bool:
    print(f"{question} [y/N] ", end="", file=io.err, flush=True)
    return io.stdin.readline().strip().lower() in ("y", "yes")


def with_agent(pick: Pick) -> Pick:
    if not pick.agent:
        raise ValueError(f"{pick.box.name} has no agent")
    return pick


def working(pick: Pick) -> Pick:
    if not with_agent(pick).agent.running:
        raise ValueError(f"{pick.box.name} isn't working; send it a prompt instead")
    return pick


COMMANDS = {"agents": agents, "prompt": prompt, "steer": steer, "interrupt": interrupt,
            "results": results, "delete": delete}


def dispatch(args, boat, settings, io) -> int:
    """Run one command. Bad input exits 2; a failure from Boat exits 1."""
    try:
        if args.command == "snapshot":
            return snapshot(boat, args, io, settings)
        return COMMANDS[args.command](boat, args, io)
    except ValueError as error:
        print(f"harbor: {error}", file=io.err)
        return 2
    except Exception as error:  # noqa: BLE001 - Boat's message, not a traceback
        print(f"harbor: {error_text(error)}", file=io.err)
        return 1
