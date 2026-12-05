"""An agent's logs, saved to a local folder rather than shown in the app.

`agent.log` is the whole session with what each tool returned; `boat.log` is
the sandbox's own events and the commands Boat ran. Both are rewritten whole each
time, from what Boat stores, so they survive the sandbox being deleted.
"""

import os
from pathlib import Path

from harbor.view import Pick

LOGS = Path(os.getenv("XDG_STATE_HOME", "~/.local/state")).expanduser() / "harbor" / "logs"


def save_logs(boat, pick: Pick, root: Path = LOGS) -> Path:
    """Write the agent's logs to <root>/<sandbox name>/ and return that folder."""
    box_id, agent_id = pick.box.id, pick.agent.id
    folder = root / (Path(pick.box.name).name or box_id)  # a name, never a path
    folder.mkdir(parents=True, exist_ok=True)
    session = [line.text for _, line in boat.events(box_id, agent_id, True)]
    (folder / "agent.log").write_text("".join(f"{text}\n" for text in session))
    events = "".join(f"{line}\n" for line in boat.sandbox_events(box_id))
    (folder / "boat.log").write_text(f"{events}\ncommands\n{boat.commands(box_id)}\n")
    return folder
