from textual.widgets import RichLog, Select, Tree

from harbor.app import Harbor, Space
from harbor.core import Agent, Box, Line, Order, SshTarget

BOX = "bx_23456789"
OFF = "bx_abcdefgh"
AGENT = "c0a8f6c2-0000-4000-8000-000000000001"


class FakeBackend:
    """Same methods as a real backend. Records every call."""

    def __init__(self, providers=("claude", "codex", "kimi", "pi")):
        self.calls = []
        self.providers = list(providers)

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
        return record

    def boxes(self):
        return [Box(BOX, "web", "ready", live=True), Box(OFF, "old", "archived", live=False)]

    def agents(self, box_id):
        self.calls.append(("agents", box_id))
        return [Agent(AGENT, "codex", None, running=True, preview="fix tests", prompts=1)]

    def events(self, box_id, agent_id):
        return [Line("prompt", "fix tests"), Line("response", "done")]


async def run(keys, cursor_down=1, inspect=lambda app: None, spaces=None, repos=None):
    backend = FakeBackend()
    app = Harbor(spaces or [Space("tacoda", "tacoda (tacoda · boat)", backend)], poll_seconds=999)
    app.load_repos = lambda: app.repos.update({"tacoda": repos or []})  # no gh in tests
    async with app.run_test() as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press(*["down"] * cursor_down)  # 0: workspace, 1: box, 2: agent
        for key in keys:
            if callable(key):
                key(app)
            elif isinstance(key, tuple):
                await pilot.press(*key)
            else:
                await pilot.press(key)
            await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        return backend, inspect(app)


def provider(name):
    """A step that picks a provider in the open form."""
    def pick(app):
        app.screen.query_one("#provider", Select).value = name
    return pick


def acted(backend):
    return [c for c in backend.calls if c[0] != "agents"]


TO_PROMPT = ["tab", "tab", "tab"]  # repo -> provider -> model -> prompt


async def test_tree_shows_workspaces_then_boxes_then_agents():
    broken = Space("parento", "parento (parento · sprites)", None, "Set SPRITE_TOKEN.")
    other = FakeBackend()
    _, shape = await run([], inspect=lambda app: [
        (n.data.space.name, [(b.data.box.name, len(b.children)) for b in n.children])
        for n in app.query_one(Tree).root.children],
        spaces=[Space("tacoda", "t", other), broken])
    assert shape == [("tacoda", [("web", 1), ("old", 0)]), ("parento", [])]
    assert ("agents", OFF) not in other.calls


async def test_lifecycle_keys_act_on_the_selected_sandbox():
    backend, _ = await run(["s", "r", "f"])
    assert acted(backend) == [("stop", BOX), ("resume", BOX), ("fork", BOX)]


async def test_new_sandbox_from_the_workspace_row():
    backend, _ = await run(["n", tuple("api"), "enter"], cursor_down=0)
    assert acted(backend) == [("create", "api")]


async def test_escape_cancels_the_question():
    backend, _ = await run(["n", tuple("api"), "escape"])
    assert acted(backend) == []


async def test_delete_needs_the_exact_id():
    backend, _ = await run(["x", tuple("nope"), "enter"])
    assert acted(backend) == []
    backend, _ = await run(["x", tuple(BOX), "enter"])
    assert acted(backend) == [("delete", BOX)]


async def test_box_keys_need_a_box():
    backend, _ = await run(["s", "a"], cursor_down=0)
    assert acted(backend) == []


async def test_agent_form_needs_a_provider():
    backend, _ = await run(["a", *TO_PROMPT, tuple("hi"), "enter"])
    assert acted(backend) == []


async def test_agent_form_runs_task_on_repo_in_selected_sandbox():
    backend, _ = await run(["a", provider("codex"), tuple("tacoda/harbor"), "tab", "tab",
                            tuple("gpt-5"), "tab", tuple("go"), "enter"])
    assert acted(backend) == [("dispatch", Order(prompt="go", provider="codex", model="gpt-5",
                                                 repo="tacoda/harbor", sandbox=BOX))]


async def test_dispatch_sends_repo_provider_model_and_prompt():
    backend, _ = await run(["d", provider("codex"), tuple("tacoda/harbor"), "tab", "tab", "tab",
                            tuple("gpt-5"), "tab", tuple("fix it"), "enter"], cursor_down=0)
    assert acted(backend) == [("dispatch", Order(prompt="fix it", provider="codex",
                                                 model="gpt-5", repo="tacoda/harbor"))]


async def test_dispatch_remembers_provider_and_model():
    backend, _ = await run(["d", provider("kimi"), "tab", "tab", "tab", tuple("m1"), "tab",
                            tuple("one"), "enter", "a", *TO_PROMPT, tuple("two"), "enter"])
    assert acted(backend)[-1] == ("dispatch", Order(prompt="two", provider="kimi", model="m1",
                                                    sandbox=BOX))


async def test_dispatch_rejects_a_bad_repo():
    backend, _ = await run(["d", provider("pi"), tuple("not a repo"), "tab", "tab", "tab", "tab",
                            tuple("go"), "enter"])
    assert acted(backend) == []


async def test_agent_keys_need_an_agent_selected():
    backend, _ = await run(["i"])
    assert acted(backend) == []


async def test_agent_keys_act_on_the_selected_agent():
    backend, _ = await run(["i", "p", tuple("go"), "enter", "t", tuple("stop"), "enter"],
                           cursor_down=2)
    agent = Agent(AGENT, "codex", None, running=True, preview="fix tests", prompts=1)
    assert acted(backend) == [("interrupt", BOX, AGENT), ("prompt", BOX, agent, "go"),
                              ("steer", BOX, AGENT, "stop")]


async def test_selecting_an_agent_shows_its_events():
    _, text = await run([], cursor_down=2, inspect=lambda app: "\n".join(
        line.text for line in app.query_one(RichLog).lines))
    assert "fix tests" in text and "done" in text


def repo(name):
    """A step that picks a repo in the open form's gh list."""
    def pick(app):
        app.screen.query_one("#repo", Select).value = name
    return pick


async def test_repo_comes_from_the_gh_list_when_there_is_one():
    backend, _ = await run(["a", repo("tacoda/kiln"), provider("pi"), *TO_PROMPT, tuple("go"),
                            "enter"], repos=["tacoda/harbor", "tacoda/kiln"])
    assert acted(backend) == [("dispatch", Order(prompt="go", provider="pi", repo="tacoda/kiln",
                                                 sandbox=BOX))]


async def test_c_opens_ssh_to_the_selected_box(monkeypatch):
    monkeypatch.setattr("harbor.app.public_key", lambda key: "ssh-ed25519 AAAA me")
    monkeypatch.setattr("harbor.app.pin", lambda target: True)
    ran = []
    monkeypatch.setattr(Harbor, "_run_ssh", lambda self, argv: ran.append(argv))
    backend = FakeBackend()
    backend.ssh = lambda box_id, key: (backend.calls.append(("ssh", box_id, key)) or
                                       SshTarget("1.2.3.4", 22, "user", "ssh-ed25519 HOST"))
    space = Space("tacoda", "t", backend)
    await run(["c"], spaces=[space])
    assert backend.calls[-1] == ("ssh", BOX, "ssh-ed25519 AAAA me")
    assert ran and ran[0][-1] == "user@1.2.3.4" and "StrictHostKeyChecking=yes" in ran[0]
