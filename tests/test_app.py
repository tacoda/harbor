from boat_sdk.models.conversation import Conversation
from boat_sdk.models.sandbox import Sandbox
from boat_sdk.models.sandbox_event import SandboxEvent
from textual.widgets import RichLog, Tree

from harbor.app import Harbor
from harbor.boat import Order

BOX = "bx_23456789"
OFF = "bx_abcdefgh"
AGENT = "c0a8f6c2-0000-4000-8000-000000000001"


def sandbox(sandbox_id: str, name: str, state: str) -> Sandbox:
    return Sandbox.model_validate(
        {"id": sandbox_id, "name": name, "state": state,
         "desktopAvailable": False, "snapshotAvailable": True}
    )


def conversation() -> Conversation:
    return Conversation.model_validate(
        {"id": AGENT, "createdAt": None, "lastPromptAt": None, "prompts": 1, "running": True,
         "lastHarness": "codex", "lastModel": None, "lastPromptPreview": "fix tests",
         "current": True}
    )


class FakeBoat:
    """Same methods as harbor.boat.Boat. Records every call."""

    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def record(*args):
            self.calls.append((name, *args))
        return record

    def sandboxes(self):
        return [sandbox(BOX, "web", "ready"), sandbox(OFF, "old", "archived")]

    def agents(self, sandbox_id):
        self.calls.append(("agents", sandbox_id))
        return [conversation()]

    def events(self, sandbox_id, agent_id):
        return [SandboxEvent(type="prompt", data={"prompt": "fix tests"}),
                SandboxEvent(type="response", data={"content": "done"})]


async def run(keys, cursor_down=0, inspect=lambda app: None):
    boat = FakeBoat()
    app = Harbor(boat, provider="claude", poll_seconds=999)
    async with app.run_test() as pilot:
        await app.workers.wait_for_complete()
        await pilot.pause()
        await pilot.press(*["down"] * cursor_down)
        for key in keys:
            await pilot.press(*key) if isinstance(key, tuple) else await pilot.press(key)
            await pilot.pause()
        await app.workers.wait_for_complete()
        await pilot.pause()
        return boat, inspect(app)


def acted(boat):
    return [c for c in boat.calls if c[0] != "agents"]


async def test_tree_lists_sandboxes_with_agents_only_for_live_ones():
    boat, shape = await run([], inspect=lambda app: [
        (n.data.sandbox.name, len(n.children)) for n in app.query_one(Tree).root.children])
    assert shape == [("web", 1), ("old", 0)]
    assert ("agents", OFF) not in boat.calls


async def test_lifecycle_keys_act_on_the_selected_sandbox():
    boat, _ = await run(["s", "r", "f"])
    assert acted(boat) == [("stop", BOX), ("resume", BOX), ("fork", BOX)]


async def test_new_sandbox_asks_for_a_name():
    boat, _ = await run(["n", tuple("api"), "enter"])
    assert acted(boat) == [("create", "api")]


async def test_escape_cancels_the_question():
    boat, _ = await run(["n", tuple("api"), "escape"])
    assert acted(boat) == []


async def test_delete_needs_the_exact_id():
    boat, _ = await run(["x", tuple("nope"), "enter"])
    assert acted(boat) == []
    boat, _ = await run(["x", tuple(BOX), "enter"])
    assert acted(boat) == [("delete", BOX)]


async def test_new_agent_form_defaults_to_the_configured_provider():
    boat, _ = await run(["a", tuple("hi"), "enter"])
    assert acted(boat) == [("new_agent", BOX, Order(prompt="hi", provider="claude"))]


async def test_dispatch_sends_repo_provider_model_and_prompt():
    boat, _ = await run(["d", tuple("tacoda/harbor"), "tab", "tab", "tab", tuple("gpt-5"),
                         "tab", tuple("fix it"), "enter"])
    assert acted(boat) == [("dispatch", Order(prompt="fix it", provider="claude",
                                              model="gpt-5", repo="tacoda/harbor"))]


async def test_dispatch_remembers_provider_and_model():
    boat, _ = await run(["d", "tab", "tab", "tab", tuple("m1"), "tab", tuple("one"), "enter",
                         "a", tuple("two"), "enter"])
    assert acted(boat)[-1] == ("new_agent", BOX, Order(prompt="two", provider="claude", model="m1"))


async def test_dispatch_rejects_a_bad_repo():
    boat, _ = await run(["d", tuple("not a repo"), "tab", "tab", "tab", "tab", tuple("go"),
                         "enter"])
    assert acted(boat) == []


async def test_agent_keys_need_an_agent_selected():
    boat, _ = await run(["i"])
    assert acted(boat) == []


async def test_agent_keys_act_on_the_selected_agent():
    boat, _ = await run(["i", "p", tuple("go"), "enter", "t", tuple("stop"), "enter"],
                          cursor_down=1)
    assert acted(boat) == [("interrupt", BOX, AGENT), ("prompt", BOX, AGENT, "go", "codex"),
                           ("steer", BOX, AGENT, "stop")]


async def test_selecting_an_agent_shows_its_events():
    _, text = await run([], cursor_down=1, inspect=lambda app: "\n".join(
        line.text for line in app.query_one(RichLog).lines))
    assert "fix tests" in text and "done" in text
