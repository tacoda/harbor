"""The Sprites backend: fly.io sprites, with each agent run as a sprite service.

Sprites have no agent API, so Harbor starts the agent CLI itself. Each agent is
a service named `harbor-<hex>` that follows the pattern from the Sprites docs:
it holds a task (so the sprite stays awake), heartbeats it, runs the CLI, then
releases the task and stops itself. A marker file stops a restarted service
from running the same task twice.
"""

import secrets

from sprites import ListOptions, SpritesClient

from harbor.core import Agent, Box, GitIdentity, Line, NotSupported, Order, SshTarget

DEFAULT_URL = "https://api.sprites.dev"
AGENT_PREFIX = "harbor-"
CLONE_TIMEOUT_SECONDS = 600
LOG_LINES = 200
# Commands that run each provider headless. `{model}` becomes `--model X` or
# nothing, and `{prompt}` becomes the task. Accounts can override or add more.
DEFAULT_AGENTS = {
    "claude": "claude -p --dangerously-skip-permissions {model} {prompt}",
    "codex": "codex exec --dangerously-bypass-approvals-and-sandbox {model} {prompt}",
}
# The task and model travel in env vars, so no user text is spliced into shell.
PROMPT_ARG = '"$HARBOR_PROMPT"'
MODEL_ARG = '${HARBOR_MODEL:+--model "$HARBOR_MODEL"}'
WAKING = ("starting", "running")


def to_box(info) -> Box:
    details = (("sprite", info.name), ("status", info.status), ("region", info.primary_region),
               ("url", info.url), ("created", info.created_at))
    # A sprite wakes on demand, so it can always take an agent.
    return Box(id=info.name, name=info.name, state=info.status, live=True, details=details)


def to_agent(service) -> Agent:
    env = service.env or {}
    running = bool(service.state and service.state.status in WAKING)
    return Agent(id=service.name, harness=env.get("HARBOR_PROVIDER"),
                 model=env.get("HARBOR_MODEL") or None, running=running,
                 preview=env.get("HARBOR_PROMPT", "")[:80])


def to_line(text: str) -> Line:
    if text.startswith("› "):
        return Line("prompt", text[2:])
    return Line("response", text)


def agent_script(agent_id: str, order: Order, command: str) -> str:
    """The service command. `agent_id` is hex and `order.folder` is a checked repo name."""
    renew = f"sprite-env curl -X PUT /v1/tasks/{agent_id} -d '{{\"expire\": \"5m\"}}'"
    hold = f"sprite-env curl -X POST /v1/tasks -d '{{\"name\": \"{agent_id}\", \"expire\": \"5m\"}}'"
    marker = f"~/.harbor/{agent_id}.started"
    repeat = "echo 'Stopped: a restart would repeat this task.'"
    return "; ".join([
        f"if [ -e {marker} ]; then {repeat}; sprite-env services stop {agent_id}; exit 0; fi",
        f"mkdir -p ~/.harbor && touch {marker}",
        'echo "› $HARBOR_PROMPT"',
        f"{hold} >/dev/null 2>&1",
        f"( while true; do {renew} >/dev/null 2>&1; sleep 60; done ) & heartbeat=$!",
        f"cd {order.folder if order.repo else '~'}",
        command,
        'kill "$heartbeat" 2>/dev/null || true',
        f"sprite-env curl -X DELETE /v1/tasks/{agent_id} >/dev/null 2>&1 || true",
        f"sprite-env services stop {agent_id} >/dev/null 2>&1 || true",
    ])


class Sprites:
    name = "sprites"

    def __init__(self, client: SpritesClient, agents: dict[str, str] | None = None,
                 workspace: str | None = None, identity: GitIdentity | None = None):
        """With a workspace, only sprites carrying its label are listed or made."""
        self.client = client
        self.identity = identity
        self.commands = {**DEFAULT_AGENTS, **(agents or {})}
        self.providers = sorted(self.commands)
        self.labels = [f"harbor-ws-{workspace}"] if workspace else []

    @staticmethod
    def client(token: str, base_url: str | None) -> SpritesClient:
        return SpritesClient(token=token, base_url=base_url or DEFAULT_URL)

    def check(self, order: Order) -> None:
        if order.snapshot:
            raise ValueError("Sprites accounts have no saved snapshots. Drop snapshot.")
        if order.provider not in self.commands:
            raise ValueError(f"No command for provider {order.provider!r} on Sprites. "
                             f"Known: {', '.join(self.providers)}. Add one under [accounts.X.agents].")

    def command(self, provider: str) -> str:
        return self.commands[provider].format(model=MODEL_ARG, prompt=PROMPT_ARG)

    # Boxes

    def boxes(self) -> list[Box]:
        found, token = [], None
        while True:
            page = self.client.list_sprites(ListOptions(max_results=100, continuation_token=token))
            found += [info for info in page.sprites if set(self.labels) <= set(info.labels)]
            if not page.has_more:
                return [to_box(info) for info in found]
            token = page.next_continuation_token

    def create(self, name: str) -> None:
        self.client.create_sprite(name, labels=self.labels or None, wait_for_capacity=True)

    def stop(self, box_id: str) -> None:
        raise NotSupported("Sprites sleep on their own when idle.")

    def resume(self, box_id: str) -> None:
        raise NotSupported("Sprites wake on their own when used.")

    def fork(self, box_id: str) -> None:
        raise NotSupported("Sprites cannot fork. Use a checkpoint in the sprite CLI.")

    def rename(self, box_id: str, name: str) -> None:
        raise NotSupported("A sprite's name is its id and cannot change.")

    def delete(self, box_id: str) -> None:
        self.client.destroy_sprite(box_id)

    def desktop_url(self, box_id: str) -> str | None:
        return self.client.get_sprite(box_id).url

    def ssh(self, box_id: str, public_key: str) -> SshTarget:
        raise NotSupported("Use `sprite console` from the sprite CLI for a shell on a sprite.")

    # Agents

    def agents(self, box_id: str) -> list[Agent]:
        services = self.client.sprite(box_id).list_services()
        return [to_agent(s) for s in services if s.name.startswith(AGENT_PREFIX)]

    def events(self, box_id: str, agent_id: str) -> list[Line]:
        log = f"/.sprite/logs/services/{agent_id}.log"
        result = self.client.sprite(box_id).run(
            "tail", "-n", str(LOG_LINES), log, capture_output=True)
        return [to_line(text) for text in (result.stdout or b"").decode(errors="replace").splitlines()]

    def dispatch(self, order: Order) -> tuple[str, str | None]:
        name = order.sandbox or order.name or f"harbor-{secrets.token_hex(3)}"
        if order.sandbox:
            self.client.get_sprite(name)  # fails here if it does not exist
        else:
            self.create(name)
        sprite = self.client.sprite(name)
        for path, data in order.files.items():
            (sprite.filesystem("/") / path.lstrip("/")).write_bytes(data)
        script = order.prepare_command(self.identity)
        if script:
            self._run_setup(sprite, script)
        return name, self._start_agent(sprite, order)

    def _run_setup(self, sprite, script: str) -> None:
        result = sprite.run("bash", "-lc", script, capture_output=True,
                            timeout=CLONE_TIMEOUT_SECONDS)
        if result.returncode != 0:
            stderr = (result.stderr or b"").decode(errors="replace")
            raise RuntimeError(f"Setup failed: {stderr[-300:]}")

    def _start_agent(self, sprite, order: Order) -> str:
        agent_id = f"{AGENT_PREFIX}{secrets.token_hex(4)}"
        env = {**order.env, "HARBOR_PROMPT": order.task(), "HARBOR_MODEL": order.model,
               "HARBOR_PROVIDER": order.provider}
        script = agent_script(agent_id, order, self.command(order.provider))
        sprite.create_service(agent_id, "bash", ["-lc", script], duration=1, env=env)
        state = sprite.get_service(agent_id).state
        if not (state and state.status in WAKING):
            sprite.start_service(agent_id, duration=1)
        return agent_id

    def prompt(self, box_id: str, agent: Agent, text: str) -> None:
        raise NotSupported("A Sprites agent runs one task. Press a to start another.")

    def steer(self, box_id: str, agent_id: str, text: str) -> None:
        raise NotSupported("A Sprites agent runs one task and cannot be steered.")

    def interrupt(self, box_id: str, agent_id: str) -> None:
        self.client.sprite(box_id).stop_service(agent_id)
