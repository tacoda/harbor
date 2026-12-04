"""What the screens show: workspaces as spaces, picks inside them, and their labels."""

from dataclasses import dataclass

from rich.text import Text

from harbor.config import Workspace
from harbor.core import Agent, Backend, Box
from harbor.local import DEFAULT_KEY, list_repos

STATE_STYLE = {"ready": "green", "idle": "green", "running": "cyan", "warm": "green",
               "error": "red"}

@dataclass(frozen=True)
class Space:
    """A workspace as the app sees it: connected, or the reason it is not."""

    name: str
    title: str
    backend: Backend | None
    error: str = ""
    workspace: Workspace | None = None

    @classmethod
    def of(cls, workspace: Workspace) -> "Space":
        try:
            return cls(workspace.name, workspace.title, workspace.connect(), workspace=workspace)
        except ValueError as error:
            return cls(workspace.name, workspace.title, None, str(error), workspace)

    @property
    def key(self) -> str:
        return self.workspace.key if self.workspace else DEFAULT_KEY

    def repos(self) -> list[str]:
        if not self.workspace:
            return []
        return list_repos(self.workspace.repo_owners, self.workspace.gh_user)


@dataclass(frozen=True)
class Pick:
    """What is in view: a workspace, a box in it, or an agent in that box."""

    space: Space
    box: Box | None = None
    agent: Agent | None = None

    @property
    def key(self) -> tuple[str, str | None, str | None]:
        return (self.space.name, self.box and self.box.id, self.agent and self.agent.id)

    @property
    def path(self) -> tuple[str, ...]:
        return tuple(part for part in self.key if part)

    @property
    def shell(self) -> bool:
        """A sandbox row (not an agent) that is up, so `ssh` can reach it."""
        return self.agent is None and bool(self.box and self.box.live)


def space_label(space: Space) -> Text:
    if space.error:
        return Text.assemble(("▲ ", "red"), (space.title, "bold"), (f"  {space.error}", "red"))
    return Text.assemble(("◆ ", "magenta"), (space.title, "bold"))


def box_label(box: Box) -> Text:
    style = STATE_STYLE.get(box.state, "dim")
    return Text.assemble(("■ ", style), box.name, (f"  {box.state}", style))


def agent_label(agent: Agent) -> Text:
    dot = ("● ", "cyan") if agent.running else ("○ ", "dim")
    preview = agent.preview or "(no prompt yet)"
    return Text.assemble(dot, (agent.harness or "agent", "bold"), "  ", (preview, "dim"))


def picks(fleet) -> list[Pick]:
    """Every workspace, sandbox, and agent in the fleet, in display order."""
    found = []
    for space, boxes in fleet:
        found.append(Pick(space))
        for box, agents in boxes:
            found.append(Pick(space, box))
            found += [Pick(space, box, agent) for agent in agents]
    return found
