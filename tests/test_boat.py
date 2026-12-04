from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from harbor.boat import Boat, Order, parse_repo


def test_delete_repeats_the_id_in_the_confirm_header():
    api = MagicMock()
    Boat(api).delete("bx_23456789")
    api.delete_sandbox.assert_called_once_with(
        x_ascii_confirm_delete="bx_23456789", sandbox_id="bx_23456789")


def test_events_come_back_oldest_first():
    api = MagicMock()
    api.events.return_value = SimpleNamespace(events=["new", "old"])
    assert Boat(api).events("bx_23456789", "c1") == ["old", "new"]
    assert api.events.call_args.kwargs["conversation"] == "c1"


def test_new_agent_starts_a_new_conversation_and_returns_its_id():
    api = MagicMock()
    api.prompt.return_value.prompt_run.conversation_id = "c9"
    assert Boat(api).new_agent("bx_23456789", Order(prompt="hi", provider="codex")) == "c9"
    request = api.prompt.call_args.args[1]
    assert (request.new, request.provider, request.prompt) == (True, "codex", "hi")


def test_parse_repo_accepts_owner_name_and_urls():
    assert parse_repo("tacoda/harbor") == "tacoda/harbor"
    assert parse_repo("https://github.com/tacoda/harbor.git") == "tacoda/harbor"
    with pytest.raises(ValueError):
        parse_repo("tacoda/harbor; rm -rf ~")


def test_order_without_repo_has_no_setup_and_a_plain_task():
    order = Order(prompt="hi", provider="codex")
    assert order.setup_script() is None
    assert order.task() == "hi"


def test_dispatch_clones_waits_then_starts_the_agent():
    api = MagicMock()
    api.create.return_value.sandbox.id = "bx_23456789"
    api.get.return_value.sandbox = SimpleNamespace(state="ready", setup_status="done")
    api.prompt.return_value.prompt_run.conversation_id = "c1"
    order = Order(prompt="fix it", provider="codex", model="gpt-5", repo="tacoda/harbor")

    assert Boat(api).dispatch(order) == "c1"
    assert "gh repo clone tacoda/harbor ~/harbor" in api.create.call_args.args[0].setup_script
    request = api.prompt.call_args.args[1]
    assert (request.provider, request.model, request.new) == ("codex", "gpt-5", True)
    assert "cloned at ~/harbor" in request.prompt


def test_dispatch_stops_when_the_clone_fails():
    api = MagicMock()
    api.get.return_value.sandbox = SimpleNamespace(
        state="ready", setup_status="failed", setup_error="auth")
    with pytest.raises(RuntimeError, match="auth"):
        Boat(api).dispatch(Order(prompt="x", provider="codex", repo="a/b"))
    api.prompt.assert_not_called()
