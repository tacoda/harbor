"""What the desktop app shows, as plain values the QML side can bind to.

The window never talks to Boat directly. This module turns Harbor's small types
(`Box`, `Agent`, `Artifact`) into the dictionaries and strings in the QML views,
with the same status words and ordering rules as the TUI.
"""

import html
from datetime import UTC, datetime

from harbor.core import Artifact, is_text_document, state_word
from harbor.view import Pick

# One status key per agent, most urgent first. The QML side maps a key to a color.
STATUS_LABEL = {
    "error": "needs attention",
    "building": "building base",
    "empty": "no crew",
    "working": "working",
    "needs-you": "needs you",
    "done": "done",
}


def status_key(pick: Pick, now: datetime | None = None) -> str:
    """What this agent needs from you, in one word: error, working, needs-you, done."""
    box, agent = pick.box, pick.agent
    if box.issue:
        return "error"
    if not agent:
        return "building" if box.live and box.labels.get("harbor/base") == "building" else "empty"
    if agent.running:
        return "working"
    if agent.asks:
        return "needs-you"
    return "done"


def status_text(pick: Pick, now: datetime | None = None) -> str:
    """The status word plus what the sandbox is doing when it isn't live."""
    key = status_key(pick, now)
    if key in ("error", "building", "empty", "working"):
        return STATUS_LABEL[key]
    stopped = "" if pick.box.live else " · stopped"
    return STATUS_LABEL[key] + stopped


def age(at: datetime | None, now: datetime | None = None) -> str:
    """`just now`, `4m ago`, `2h ago`, `3d ago`."""
    if at is None:
        return ""
    now = now or datetime.now(UTC)
    seconds = max((now - at).total_seconds(), 0)
    if seconds < 60:
        return "just now"
    for divisor, suffix in ((3600, "m"), (86400, "h")):
        if seconds < divisor:
            return f"{int(seconds / (60 if suffix == 'm' else 3600))}{suffix} ago"
    return f"{int(seconds / 86400)}d ago"


def agent_row(pick: Pick, now: datetime | None = None) -> dict:
    """One agent as the sidebar shows it."""
    now = now or datetime.now(UTC)
    box, agent = pick.box, pick.agent
    key = status_key(pick, now)
    labels = box.labels
    harness = (agent.harness if agent else None) or labels.get("harbor/harness") or (
        "sandbox" if not agent else "agent")
    task = (agent.preview if agent else "") or labels.get("harbor/task") or (
        "Base image" if box.live and labels.get("harbor/base") == "building" else box.name)
    repo = labels.get("harbor/repo", "")
    stops_at = box.stops_at
    soon = bool(stops_at and box.live and (stops_at - now).total_seconds() < 15 * 60)
    return {
        "boxId": box.id,
        "agentId": agent.id if agent else "",
        "task": task,
        "repo": repo,
        "harness": harness,
        "model": (agent.model if agent else "") or labels.get("harbor/model") or "",
        "status": key,
        "statusLabel": status_text(pick, now),
        "running": bool(agent and agent.running),
        "asks": bool(agent and agent.asks),
        "live": box.live,
        "stopSoon": soon,
        "cost": box.cost if box.cost is not None else -1.0,
        "sandbox": box.name,
        "state": state_word(box.state),
        "issue": box.issue or "",
        "age": age(agent.last_active if agent else None, now),
        "baseBuilding": box.live and labels.get("harbor/base") == "building",
    }


def summary(fleet: list[Pick]) -> str:
    """`2 working · $2.99 this month`, or nothing to say yet."""
    working = sum(1 for p in fleet if p.agent and p.agent.running)
    costs = [p.box.cost for p in fleet if p.box.cost is not None]
    parts = [f"{working} working" if working else "all quiet"]
    if costs:
        parts.append(f"${sum(costs):.2f} this month")
    return " · ".join(parts)


def selected_detail(pick: Pick, now: datetime | None = None) -> dict:
    """The header above the tabs: task, status, model, repo, sandbox."""
    row = agent_row(pick, now)
    row["statusText"] = status_text(pick, now)
    row["stateText"] = state_word(pick.box.state)
    row["stopAt"] = pick.box.stops_at.strftime("%H:%M") if pick.box.stops_at else ""
    return row


def harbor_zone(row: dict) -> str:
    """Where this agent's boat sits in the control plane."""
    status, live = row["status"], row["live"]
    if status == "error":
        return "drydock"
    if status in ("building", "empty"):
        return "shipyard"
    if not live:
        return "anchorage"
    if status == "working":
        return "water"
    if status == "needs-you":
        return "quay"
    return "slips"


def harbor_rows(fleet: list[Pick], now: datetime | None = None) -> list[dict]:
    """Every agent as a boat, with its zone and its slot within that zone."""
    now = now or datetime.now(UTC)
    rows = [agent_row(pick, now) for pick in fleet]
    counts: dict[str, int] = {}
    for row in rows:
        row["zone"] = harbor_zone(row)
        row["slot"] = counts.get(row["zone"], 0)
        counts[row["zone"]] = row["slot"] + 1
    for row in rows:
        row["count"] = counts[row["zone"]]
    return rows


def result_rows(pick: Pick) -> list[dict]:
    """Every reply with text, newest first. Tool-only turns have no reply."""
    results = sorted(pick.agent.results if pick.agent else (),
                     key=lambda r: r.at.timestamp() if r.at else 0, reverse=True)
    return [{"text": r.text.strip(),
             "time": r.at.astimezone().strftime("%H:%M") if r.at else "",
             "date": r.at.astimezone().strftime("%b %d") if r.at else "",
             "index": i} for i, r in enumerate(results)]


def artifact_rows(items: list[Artifact]) -> list[dict]:
    return [{"kind": item.kind, "title": item.title, "ref": item.ref, "index": i}
            for i, item in enumerate(items)]


# The viewer's HTML. Qt's rich text understands inline colors and a monospace family,
# not stylesheets, so a diff becomes one span per line and a file comes from Pygments.

DIFF_COLORS = {
    "header": "#b18cff",
    "hunk": "#5b9dff",
    "add": "#67e8f9",
    "del": "#fb7185",
    "meta": "#f6d365",
}
MONO = "Menlo, monospace"


def escaped(text: str) -> str:
    return html.escape(text, quote=False)


def diff_html(text: str) -> str:
    """A unified diff as colored HTML: headers, hunks, additions, deletions."""
    rows = []
    for line in text.splitlines():
        if line.startswith(("diff --git", "###", "+++", "---", "Index:")):
            color = DIFF_COLORS["header"]
        elif line.startswith("@@"):
            color = DIFF_COLORS["hunk"]
        elif line.startswith("+"):
            color = DIFF_COLORS["add"]
        elif line.startswith("-"):
            color = DIFF_COLORS["del"]
        elif line.startswith(("commit ", "Author:", "Date:")):
            color = DIFF_COLORS["meta"]
        else:
            color = ""
        style = f'color:{color};white-space:pre;' if color else "white-space:pre;"
        rows.append(f'<span style="{style}">{escaped(line) or " "}</span>')
    return f'<pre style="font-family:{MONO};font-size:12px;line-height:1.35;">' + "\n".join(rows) + "</pre>"


def file_html(path: str, text: str) -> str:
    """Syntax colors for a changed file, with Pygments' inline styles. Plain on failure."""
    try:
        from pygments import highlight
        from pygments.formatters import HtmlFormatter
        from pygments.lexers import TextLexer, guess_lexer_for_filename
        try:
            lexer = guess_lexer_for_filename(path, text)
        except Exception:  # noqa: BLE001 - an unknown file is shown as plain text
            lexer = TextLexer()
        formatter = HtmlFormatter(nowrap=True, noclasses=True, style="native")
        body = highlight(text, lexer, formatter)
        body = body.replace("background-color: #202020;", "")
        return f'<pre style="font-family:{MONO};font-size:12px;line-height:1.4;">{body}</pre>'
    except Exception:  # noqa: BLE001 - the file still shows, just without colors
        return f'<pre style="font-family:{MONO};font-size:12px;line-height:1.4;">{escaped(text)}</pre>'


def artifact_preview(item: Artifact, text: str) -> dict:
    base = {"kind": item.kind, "title": item.title, "ref": item.ref, "text": text,
            "html": "", "image": "", "note": ""}
    if item.kind == "diff":
        base["html"] = diff_html(text)
    elif item.kind == "file":
        base["html"] = file_html(item.ref or item.title, text)
    elif item.kind == "document":
        if is_text_document(item.ref):
            base["html"] = file_html(item.ref or item.title, text)
        else:
            base["note"] = "This document opens in its default app."
    return base


def human_size(size: int | None) -> str:
    if not size:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return ""
