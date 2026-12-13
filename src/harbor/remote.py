"""The operations that wake a sandbox first, shared by the TUI and the desktop app.

Keeping them in one place means the two surfaces cannot drift on the things that
matter: the SSH key Harbor authorizes and pins, the desktop URL, and the UAT
serve command.
"""

from harbor.core import Order
from harbor.local import pin, public_key, ssh_command


def console_argv(boat, settings, box_id: str) -> list[str]:
    """Wake the sandbox, authorize the public key, pin the host key, and return `ssh`."""
    boat.wake(box_id)
    key = settings.key
    target = boat.ssh(box_id, public_key(key))
    return ssh_command(target, key, pinned=pin(target))


def desktop_url(boat, box_id: str) -> str | None:
    boat.wake(box_id)
    return boat.desktop_url(box_id)


def serve_for_uat(boat, box_id: str, repo: str, commands) -> str:
    """Run the repo's serve command in its clone and return the public URL."""
    boat.wake(box_id)
    folder = Order(prompt="", provider="", repo=repo).folder
    return boat.serve(box_id, folder, commands.serve, commands.port)


def prompt(boat, box_id: str, agent, text: str) -> None:
    """A follow-up prompt on a sandbox that may be stopped."""
    boat.wake(box_id)
    boat.prompt(box_id, agent, text)
