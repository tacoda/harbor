"""The managed order list: orders you can run now or on a schedule, in dependency order.

Each order starts its own agent and sandbox. A dependency means "do not start this
order until the order it depends on has finished its turn". Dependencies are
validated as a DAG, and a run waits for each agent's turn before the next order.
"""

import fcntl
import json
import os
import time
import tomllib
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from harbor import schedule
from harbor.core import Order, parse_repo

ORDER_LIST_PATH = Path(
    os.getenv("HARBOR_ORDERS", "~/.config/harbor/orders.toml")).expanduser()
LOCK_PATH = Path("~/.local/state/harbor/order-scheduler.lock").expanduser()
ORDER_KEYS = {"name", "prompt", "provider", "repo", "model", "snapshot", "enabled",
              "depends_on", "every", "at", "days", "last_run", "last_status", "last_message"}
LIST_KEYS = {"enabled", "every", "at", "days", "last_run", "last_status", "last_message"}
WAIT_TIMEOUT = 2 * 60 * 60  # a turn may take a while; dependencies wait for it


@dataclass(frozen=True)
class ManagedOrder:
    name: str
    prompt: str
    provider: str
    repo: str = ""
    model: str = ""
    snapshot: str = ""
    enabled: bool = True
    depends_on: tuple[str, ...] = ()
    every: str = ""
    at: str = ""
    days: tuple[str, ...] = ()
    last_run: datetime | None = None
    last_status: str = ""
    last_message: str = ""

    @property
    def scheduled(self) -> bool:
        return bool(self.every or self.at)

    def next_run(self, now: datetime):
        return schedule.next_run(now, self.every, self.at, self.days, self.last_run)

    def due(self, now: datetime) -> bool:
        return self.enabled and schedule.due(now, self.every, self.at, self.days, self.last_run)

    def order(self, settings) -> Order:
        return Order(prompt=self.prompt, provider=self.provider, model=self.model,
                     repo=self.repo, snapshot=self.snapshot,
                     setup=settings.commands_for(self.repo).setup)

    def form(self) -> dict:
        return {"name": self.name, "prompt": self.prompt, "provider": self.provider,
                "repo": self.repo, "model": self.model, "snapshot": self.snapshot,
                "enabled": self.enabled, "depends_on": list(self.depends_on),
                "every": self.every, "at": self.at, "days": list(self.days)}


@dataclass(frozen=True)
class OrderList:
    orders: tuple[ManagedOrder, ...] = ()
    enabled: bool = True
    every: str = ""
    at: str = ""
    days: tuple[str, ...] = ()
    last_run: datetime | None = None
    last_status: str = ""
    last_message: str = ""

    def by_name(self) -> dict[str, ManagedOrder]:
        return {order.name: order for order in self.orders}

    def next_run(self, now: datetime):
        return schedule.next_run(now, self.every, self.at, self.days, self.last_run)

    def due(self, now: datetime) -> bool:
        return self.enabled and schedule.due(now, self.every, self.at, self.days, self.last_run)

    def form(self) -> dict:
        return {"enabled": self.enabled, "every": self.every, "at": self.at,
                "days": list(self.days), "schedule": schedule.summarize(self.every, self.at,
                                                                       self.days)}


def _last(value):
    return schedule.parse_last_run(value)


def _parse_order(index: int, raw: dict, path: Path) -> ManagedOrder:
    unknown = set(raw) - ORDER_KEYS
    if unknown:
        raise ValueError(f"{path}: order {index + 1}: unknown keys "
                         f"{', '.join(sorted(unknown))}")
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError(f"{path}: order {index + 1} needs a name")
    prompt = str(raw.get("prompt") or "").strip()
    if not prompt:
        raise ValueError(f"{path}: order {name} needs a prompt")
    provider = str(raw.get("provider") or "").strip()
    if not provider:
        raise ValueError(f"{path}: order {name} needs a provider")
    repo = str(raw.get("repo") or "").strip()
    if repo:
        repo = parse_repo(repo)
    every, at, days = schedule.normalize(raw.get("every", ""), raw.get("at", ""),
                                         raw.get("days", ()))
    depends = tuple(str(item).strip() for item in raw.get("depends_on") or ()
                    if str(item).strip())
    return ManagedOrder(
        name=name, prompt=prompt, provider=provider, repo=repo,
        model=str(raw.get("model") or "").strip(),
        snapshot=str(raw.get("snapshot") or "").strip(),
        enabled=bool(raw.get("enabled", True)), depends_on=depends,
        every=every, at=at, days=days, last_run=_last(raw.get("last_run")),
        last_status=str(raw.get("last_status") or ""),
        last_message=str(raw.get("last_message") or ""),
    )


def _validate(orders: list[ManagedOrder], path: Path) -> None:
    names = [order.name for order in orders]
    duplicates = {name for name in names if names.count(name) > 1}
    if duplicates:
        raise ValueError(f"{path}: duplicate orders: {', '.join(sorted(duplicates))}")
    known = set(names)
    for order in orders:
        missing = [name for name in order.depends_on if name not in known]
        if missing:
            raise ValueError(f"{path}: {order.name} depends on unknown "
                             f"{', '.join(missing)}")
    _topological(orders, set(names), path)


def _topological(orders: list[ManagedOrder], names: set[str], path: Path) -> list[ManagedOrder]:
    by_name = {order.name: order for order in orders}
    found, done, visiting = [], set(), set()

    def visit(name: str) -> None:
        if name in done or name not in names:
            return
        if name in visiting:
            raise ValueError(f"{path}: dependency cycle through {name}")
        visiting.add(name)
        for dependency in by_name[name].depends_on:
            visit(dependency)
        visiting.remove(name)
        done.add(name)
        found.append(by_name[name])

    for name in [order.name for order in orders]:
        visit(name)
    return found


def load(path: Path | None = None) -> OrderList:
    path = path or ORDER_LIST_PATH
    if not path.exists():
        return OrderList()
    raw = tomllib.loads(path.read_text())
    unknown = set(raw) - {"list", "order"}
    if unknown:
        raise ValueError(f"{path}: unknown keys {', '.join(sorted(unknown))}")
    table = raw.get("list", {})
    unknown = set(table) - LIST_KEYS
    if unknown:
        raise ValueError(f"{path}: list: unknown keys {', '.join(sorted(unknown))}")
    every, at, days = schedule.normalize(table.get("every", ""), table.get("at", ""),
                                         table.get("days", ()))
    orders = [_parse_order(i, item, path) for i, item in enumerate(raw.get("order", []))]
    _validate(orders, path)
    return OrderList(orders=tuple(orders), enabled=bool(table.get("enabled", True)),
                     every=every, at=at, days=days, last_run=_last(table.get("last_run")),
                     last_status=str(table.get("last_status") or ""),
                     last_message=str(table.get("last_message") or ""))


def save(order_list: OrderList, path: Path | None = None) -> None:
    path = path or ORDER_LIST_PATH
    _validate(list(order_list.orders), path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["# Harbor order list. Written by the desktop app.", ""]
    if (order_list.every or order_list.at or not order_list.enabled
            or order_list.last_run or order_list.last_status):
        lines.append("[list]")
        if not order_list.enabled:
            lines.append("enabled = false")
        for key, value in (("every", order_list.every), ("at", order_list.at)):
            if value:
                lines.append(f"{key} = {_toml(value)}")
        if order_list.days:
            lines.append(f"days = {_toml(list(order_list.days))}")
        if order_list.last_run:
            lines.append(f"last_run = {_toml(order_list.last_run.isoformat())}")
        if order_list.last_status:
            lines.append(f"last_status = {_toml(order_list.last_status)}")
        if order_list.last_message:
            lines.append(f"last_message = {_toml(order_list.last_message)}")
        lines.append("")
    for order in order_list.orders:
        lines.append("[[order]]")
        lines.append(f"name = {_toml(order.name)}")
        lines.append(f"prompt = {_toml(order.prompt)}")
        lines.append(f"provider = {_toml(order.provider)}")
        for key, value in (("repo", order.repo), ("model", order.model),
                           ("snapshot", order.snapshot)):
            if value:
                lines.append(f"{key} = {_toml(value)}")
        if not order.enabled:
            lines.append("enabled = false")
        if order.depends_on:
            lines.append(f"depends_on = {_toml(list(order.depends_on))}")
        for key, value in (("every", order.every), ("at", order.at)):
            if value:
                lines.append(f"{key} = {_toml(value)}")
        if order.days:
            lines.append(f"days = {_toml(list(order.days))}")
        if order.last_run:
            lines.append(f"last_run = {_toml(order.last_run.isoformat())}")
        if order.last_status:
            lines.append(f"last_status = {_toml(order.last_status)}")
        if order.last_message:
            lines.append(f"last_message = {_toml(order.last_message)}")
        lines.append("")
    _write(path, "\n".join(lines).rstrip() + "\n")


def _write(path: Path, text: str) -> None:
    import tempfile
    with tempfile.NamedTemporaryFile("w", dir=path.parent, prefix=".harbor-orders-",
                                     suffix=".toml", delete=False) as handle:
        temp = Path(handle.name)
        handle.write(text)
    try:
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _toml(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml(item) for item in value) + "]"
    return json.dumps(str(value))


def update_status(name: str, status: str, message: str = "",
                  path: Path | None = None) -> None:
    """Record one attempt without overwriting edits to other orders."""
    path = path or ORDER_LIST_PATH
    try:
        order_list = load(path)
    except (OSError, ValueError):
        return
    when = datetime.now().astimezone()
    orders = tuple(replace(order, last_run=when, last_status=status,
                           last_message=message[:500])
                   if order.name == name else order
                   for order in order_list.orders)
    if orders != order_list.orders:
        save(replace(order_list, orders=orders), path)


def update_list_status(status: str, message: str = "", path: Path | None = None) -> None:
    path = path or ORDER_LIST_PATH
    try:
        order_list = load(path)
    except (OSError, ValueError):
        return
    save(replace(order_list, last_run=datetime.now().astimezone(), last_status=status,
                 last_message=message[:500]), path)


def wait_for_agent(boat, box_id: str, agent_id: str, poll: float = 5,
                   timeout: int = WAIT_TIMEOUT) -> None:
    """Wait until the agent's turn is over, so a dependent order starts after it."""
    deadline = time.monotonic() + timeout
    seen_running = False
    while time.monotonic() < deadline:
        try:
            agents = boat.agents(box_id)
        except Exception:  # noqa: BLE001 - a stopped sandbox means the turn is over
            return
        found = next((agent for agent in agents if agent.id == agent_id), None)
        if found:
            if found.running:
                seen_running = True
            elif seen_running or (found.prompts or 0) >= 1:
                return
        time.sleep(poll)
    raise TimeoutError(f"agent {agent_id} was still running after {timeout // 60} minutes")


def _dependencies(order: ManagedOrder, by_name: dict[str, ManagedOrder],
                  include_ok: bool) -> set[str]:
    names = set()
    for dependency in order.depends_on:
        found = by_name.get(dependency)
        if found is None:
            continue
        names.add(dependency)
        if include_ok or found.last_status != "ok":
            names |= _dependencies(found, by_name, include_ok)
    return names


def run(boat, settings, names: list[str] | None = None, *, all_orders: bool = False,
        force: bool = False, path: Path | None = None, log=lambda text: None,
        wait: bool = True) -> list[tuple[str, str]]:
    """Run selected orders (and needed dependencies) in dependency order.

    Each order starts its own agent and sandbox. A dependent starts only after the
    agent it depends on has finished its turn. Returns [(order, status)].
    """
    path = path or ORDER_LIST_PATH
    order_list = load(path)
    by_name = order_list.by_name()
    if all_orders:
        wanted = {order.name for order in order_list.orders if order.enabled}
    else:
        wanted = set(names or ())
    if not wanted:
        return []
    missing = [name for name in wanted if name not in by_name]
    if missing:
        raise ValueError(f"unknown orders: {', '.join(sorted(missing))}")
    for name in list(wanted):
        wanted |= _dependencies(by_name[name], by_name, force)
    selected = _topological(list(order_list.orders), wanted, path)
    results: list[tuple[str, str]] = []
    failed_or_skipped: set[str] = set()
    for order in selected:
        blocked = [dep for dep in order.depends_on if dep in failed_or_skipped]
        if blocked:
            message = f"skipped: depends on {', '.join(blocked)}"
            log(f"{order.name}: {message}")
            update_status(order.name, "skipped", message, path)
            results.append((order.name, "skipped"))
            failed_or_skipped.add(order.name)
            continue
        log(f"{order.name}: starting")
        try:
            box_id, agent_id = boat.start_agent(order.order(settings),
                                                 settings.auto_stop_seconds,
                                                 settings.env_values())
            message = f"sandbox {box_id} · agent {agent_id}"
            if wait:
                wait_for_agent(boat, box_id, agent_id)
                message += " · turn finished"
            update_status(order.name, "ok", message, path)
            results.append((order.name, "ok"))
            log(f"{order.name}: done")
        except Exception as error:  # noqa: BLE001 - one failed order must not stop the list
            message = str(error)[:500]
            update_status(order.name, "failed", message, path)
            results.append((order.name, "failed"))
            failed_or_skipped.add(order.name)
            log(f"{order.name}: failed: {message}")
    return results


def run_due(boat, settings, path: Path | None = None, now: datetime | None = None,
            log=lambda text: None) -> list[tuple[str, str]]:
    path = path or ORDER_LIST_PATH
    now = now or datetime.now().astimezone()
    order_list = load(path)
    due_names = {order.name for order in order_list.orders if order.due(now)}
    list_due = order_list.due(now)
    if list_due:
        due_names |= {order.name for order in order_list.orders if order.enabled}
    if not due_names:
        return []
    if list_due:
        log("order list: due")
    results = run(boat, settings, sorted(due_names), force=list_due, path=path, log=log)
    if list_due:
        failed = any(status != "ok" for _, status in results)
        update_list_status("failed" if failed else "ok",
                           ", ".join(f"{name}: {status}" for name, status in results), path)
    return results


def run_all(boat, settings, path: Path | None = None, log=lambda text: None):
    return run(boat, settings, all_orders=True, force=True, path=path, log=log)


class SchedulerLock:
    """One scheduler per machine: the desktop app or the daemon, not both."""

    def __init__(self, path: Path = LOCK_PATH):
        self.handle = None
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = path.open("w")
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            handle.close()
            return
        handle.write(f"{os.getpid()}\n")
        handle.flush()
        self.handle = handle

    @property
    def active(self) -> bool:
        return self.handle is not None

    def release(self) -> None:
        if self.handle:
            fcntl.flock(self.handle, fcntl.LOCK_UN)
            self.handle.close()
            self.handle = None
