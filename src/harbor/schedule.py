"""When a recurring order runs: `every 30m`, or `at 09:00` on chosen days."""

import re
from datetime import datetime, timedelta

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
EVERY = re.compile(r"^(\d+)\s*([smhd])$", re.IGNORECASE)
TIME = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_every(text: str) -> int:
    """`30m` or `2h` as seconds. A bad value is a configuration mistake."""
    match = EVERY.fullmatch((text or "").strip())
    if not match:
        raise ValueError(f"Every must look like 30m, 2h, or 1d, not {text!r}")
    amount, unit = int(match.group(1)), match.group(2).lower()
    if amount <= 0:
        raise ValueError("Every must be longer than zero.")
    return amount * {"s": 1, "m": 60, "h": 3600, "d": 86400}[unit]


def parse_at(text: str) -> tuple[int, int]:
    match = TIME.fullmatch((text or "").strip())
    if not match:
        raise ValueError(f"Time must look like 09:00, not {text!r}")
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError("Time must be between 00:00 and 23:59.")
    return hour, minute


def parse_days(values) -> tuple[str, ...]:
    if isinstance(values, str):
        values = values.replace(",", " ").split()
    days = tuple(str(day).strip().lower()[:3] for day in values or () if str(day).strip())
    unknown = [day for day in days if day not in DAYS]
    if unknown:
        raise ValueError(f"Unknown days: {', '.join(unknown)}")
    return tuple(dict.fromkeys(days))


def normalize(every: str = "", at: str = "", days=()) -> tuple[str, str, tuple[str, ...]]:
    """Validate a recurrence. Empty `every` and `at` means it only runs when asked."""
    every, at = (every or "").strip().lower(), (at or "").strip()
    days = parse_days(days)
    if every and at:
        raise ValueError("Choose either every or at, not both.")
    if every:
        parse_every(every)
        if days:
            raise ValueError("Days apply to at, not every.")
    if at:
        parse_at(at)
    elif days:
        raise ValueError("Days need an at time.")
    return every, at, days


def next_run(now: datetime, every: str = "", at: str = "", days=(), last_run=None):
    """The next time this recurrence is due, or None when it has no schedule."""
    every, at, days = normalize(every, at, days)
    if every:
        return (last_run or now) + timedelta(seconds=parse_every(every))
    if at:
        hour, minute = parse_at(at)
        candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if last_run:
            if candidate <= last_run:
                candidate += timedelta(days=1)
        elif candidate <= now:
            candidate += timedelta(days=1)
        if days:
            wanted = {DAYS.index(day) for day in days}
            while candidate.weekday() not in wanted:
                candidate += timedelta(days=1)
        return candidate
    return None


def due(now: datetime, every: str = "", at: str = "", days=(), last_run=None) -> bool:
    moment = next_run(now, every, at, days, last_run)
    return moment is not None and moment <= now


def summarize(every: str = "", at: str = "", days=()) -> str:
    every, at, days = normalize(every, at, days)
    if every:
        return f"every {every}"
    if at:
        named = ", ".join(day.capitalize() for day in days)
        return f"{named + ' at ' if named else 'daily at '}{at}"
    return "when I run it"


def parse_last_run(text: str | None):
    return datetime.fromisoformat(text) if text else None
