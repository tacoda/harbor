from inspect import iscoroutinefunction

from textual.widgets import RichLog, Select, Static

from harbor.app import Harbor, Space, picks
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
        app.select(picks(app.fleet)[cursor_down])  # 0: workspace, 1: box, 2: agent
        for key in keys:
            if iscoroutinefunction(key):
                await key(app, pilot)
            elif callable(key):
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
# On `d` with a running sandbox: repo -> sandbox -> name -> provider -> model
TO_MODEL_NEW = ["tab", "tab", "tab", "tab"]


def log_text(app):
    return "\n".join(line.text for line in app.query_one(RichLog).lines)


async def test_overview_lists_workspaces_then_boxes_then_agents():
    broken = Space("parento", "parento (parento · sprites)", None, "Set SPRITE_TOKEN.")
    other = FakeBackend()
    _, text = await run([], cursor_down=0, spaces=[Space("tacoda", "t", other), broken],
                        inspect=lambda app: (app.select(None), log_text(app))[1])
    assert [line.split()[1] for line in text.splitlines()] == [
        "t", "web", "codex", "old", "parento"]
    assert ("agents", OFF) not in other.calls


async def test_the_first_workspace_is_current_at_start():
    _, name = await run([], cursor_down=0, inspect=lambda app: app.current.space.name)
    assert name == "tacoda"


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
    backend, _ = await run(["d", provider("codex"), tuple("tacoda/harbor"), *TO_MODEL_NEW,
                            tuple("gpt-5"), "tab", tuple("fix it"), "enter"], cursor_down=0)
    assert acted(backend) == [("dispatch", Order(prompt="fix it", provider="codex",
                                                 model="gpt-5", repo="tacoda/harbor"))]


async def test_dispatch_remembers_provider_and_model():
    backend, _ = await run(["d", provider("kimi"), *TO_MODEL_NEW, tuple("m1"), "tab",
                            tuple("one"), "enter", "a", *TO_PROMPT, tuple("two"), "enter"])
    assert acted(backend)[-1] == ("dispatch", Order(prompt="two", provider="kimi", model="m1",
                                                    sandbox=BOX))


async def test_dispatch_rejects_a_bad_repo():
    backend, _ = await run(["d", provider("pi"), tuple("not a repo"), *TO_MODEL_NEW, "tab",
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
    _, text = await run([], cursor_down=2, inspect=log_text)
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


async def find(app, pilot, query):
    await pilot.press("slash")
    await pilot.pause()
    await pilot.press(*query)
    await pilot.pause(0.3)
    await pilot.press("enter")
    await pilot.pause()


async def test_search_finds_a_sandbox_and_makes_it_current():
    async def step(app, pilot):
        await find(app, pilot, "sandbox old")
    _, key = await run([step], cursor_down=0, inspect=lambda app: app.current.key)
    assert key == ("tacoda", OFF, None)


async def test_search_finds_an_agent_and_shows_its_output():
    async def step(app, pilot):
        await find(app, pilot, "agent codex")
    _, (key, text) = await run([step], cursor_down=0,
                               inspect=lambda app: (app.current.key, log_text(app)))
    assert key == ("tacoda", BOX, AGENT) and "done" in text


async def test_search_offers_shells_only_for_live_sandboxes():
    _, texts = await run([], inspect=lambda app: [text for text, _, _ in app.entries()])
    assert "shell web · tacoda" in texts
    assert not any(text.startswith("shell old") for text in texts)


async def test_detail_shows_the_hint_with_nothing_current():
    _, text = await run([], spaces=[Space("x", "x", None, "Set it.")], cursor_down=0,
                        inspect=lambda app: (app.select(None),
                                             str(app.query_one("#detail", Static).render()))[1])
    assert "ctrl+p" in text


def sandbox(box_id):
    """A step that picks a running sandbox in the open dispatch form."""
    def pick(app):
        app.screen.query_one("#sandbox", Select).value = box_id
    return pick


async def test_dispatch_can_target_a_running_sandbox():
    backend, _ = await run(["d", provider("pi"), sandbox(BOX), "tab", "tab", tuple("my-name"),
                            "tab", "tab", "tab", tuple("go"), "enter"], cursor_down=0)
    assert acted(backend) == [("dispatch", Order(prompt="go", provider="pi", sandbox=BOX))]


async def test_dispatch_offers_only_running_sandboxes():
    async def options(app, pilot):
        await pilot.press("d")
        await pilot.pause()
        app.seen = [value for _, value in app.screen.query_one("#sandbox", Select)._options
                    if value is not Select.NULL]
        await pilot.press("escape")
    _, seen = await run([options], cursor_down=0, inspect=lambda app: app.seen)
    assert seen == [BOX]
