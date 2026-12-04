from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.models.sandbox_event import SandboxEvent

from harbor.boat import Boat, Queued, create_request, frame_update
from harbor.core import Agent, GitIdentity, Line, Order, Transcript, Update, parse_repo

ID = "bx_23456789"


def fake_api():
    """A mock with BoatApi's real signatures, so a wrong parameter name fails."""
    return create_autospec(BoatApi, instance=True)


def test_delete_repeats_the_id_in_the_confirm_header():
    api = fake_api()
    Boat(api).delete(ID)
    api.delete_sandbox.assert_called_once_with(x_ascii_confirm_delete=ID, sandbox_id=ID)


def test_events_come_back_oldest_first_as_lines():
    api = fake_api()
    api.events.return_value = SimpleNamespace(events=[
        SandboxEvent(type="response", data={"content": "done"}),
        SandboxEvent(type="prompt", data={"prompt": "go"})])
    assert Boat(api).events(ID, "c1") == [Line("prompt", "go"), Line("response", "done")]
    assert api.events.call_args.kwargs["conversation"] == "c1"


def test_new_agent_starts_a_new_conversation_and_returns_its_id():
    api = fake_api()
    api.prompt.return_value.prompt_run.conversation_id = "c9"
    assert Boat(api).new_agent(ID, Order(prompt="hi", provider="codex")) == "c9"
    request = api.prompt.call_args.args[1]
    assert (request.new, request.provider, request.prompt) == (True, "codex", "hi")


def test_prompt_continues_with_the_agents_harness():
    api = fake_api()
    Boat(api).prompt(ID, Agent("c0a8f6c2-0000-4000-8000-000000000001", "codex", None, running=False), "more")
    request = api.prompt.call_args.args[1]
    assert (request.provider, request.prompt) == ("codex", "more")


def test_check_rejects_an_unknown_provider():
    with pytest.raises(ValueError):
        Boat(fake_api()).check(Order(prompt="x", provider="gpt"))


def test_parse_repo_accepts_owner_name_and_urls():
    assert parse_repo("tacoda/harbor") == "tacoda/harbor"
    assert parse_repo("https://github.com/tacoda/harbor.git") == "tacoda/harbor"
    with pytest.raises(ValueError):
        parse_repo("tacoda/harbor; rm -rf ~")


def test_order_without_repo_has_a_plain_task():
    assert Order(prompt="hi", provider="codex").task() == "hi"


def test_create_request_carries_snapshot_env_and_files():
    order = Order(prompt="x", provider="codex", snapshot="base", env={"A": "1"},
                  files={"/home/user/a.txt": b"hi", "/tmp/b.bin": b"\xff\x00"})
    request = create_request(order)
    assert (request.var_from, request.env, request.setup_script) == ("base", {"A": "1"}, None)
    text, binary = request.files
    assert (text.content, text.encoding) == ("hi", "utf8")
    assert (binary.content, binary.encoding) == ("/wA=", "base64")


def test_dispatch_clones_waits_then_starts_the_agent():
    api = fake_api()
    api.create.return_value.sandbox.id = ID
    api.get.return_value.sandbox = SimpleNamespace(state="ready", setup_status="done")
    api.prompt.return_value.prompt_run.conversation_id = "c1"
    order = Order(prompt="fix it", provider="codex", model="gpt-5", repo="tacoda/harbor")

    assert Boat(api).dispatch(order) == (ID, "c1")
    assert "gh repo clone tacoda/harbor ~/harbor" in api.create.call_args.kwargs["create_sandbox_request"].setup_script
    request = api.prompt.call_args.args[1]
    assert (request.provider, request.model, request.new) == ("codex", "gpt-5", True)
    assert "cloned at ~/harbor" in request.prompt


def test_dispatch_stops_when_the_clone_fails():
    api = fake_api()
    api.get.return_value.sandbox = SimpleNamespace(
        state="ready", setup_status="failed", setup_error="auth")
    with pytest.raises(RuntimeError, match="auth"):
        Boat(api).dispatch(Order(prompt="x", provider="codex", repo="a/b"))
    api.prompt.assert_not_called()


def stub_live_api(state="archived"):
    api = fake_api()
    stopped = SimpleNamespace(id=ID, name="web", state=state, error=None)
    api.sandboxes.return_value.sandboxes = [stopped]
    api.get.return_value.sandbox = SimpleNamespace(id=ID, state="ready", setup_status=None,
                                                   error=None)
    api.command.return_value = SimpleNamespace(
        actual_instance=SimpleNamespace(success=True, stderr=""))
    api.prompt.return_value.prompt_run.conversation_id = "c2"
    return api


def test_dispatch_into_existing_sandbox_resumes_clones_and_prompts():
    api = stub_live_api()
    order = Order(prompt="go", provider="pi", repo="tacoda/harbor", sandbox="web")
    assert Boat(api).dispatch(order) == (ID, "c2")
    api.create.assert_not_called()
    api.resume.assert_called_once_with(ID)
    command = api.command.call_args.args[1].command
    assert command.startswith("[ -d ~/harbor ] || gh repo clone tacoda/harbor ~/harbor")


def test_dispatch_into_a_running_sandbox_skips_resume():
    api = stub_live_api(state="running")
    Boat(api).dispatch(Order(prompt="go", provider="pi", sandbox="web"))
    api.resume.assert_not_called()
    api.command.assert_not_called()


def test_find_refuses_an_ambiguous_name():
    api = stub_live_api()
    api.sandboxes.return_value.sandboxes *= 2
    with pytest.raises(ValueError, match="2 sandboxes"):
        Boat(api).find("web")


def test_ssh_authorizes_the_key_and_reads_the_endpoint():
    api = fake_api()
    api.ssh_key.return_value = SimpleNamespace(ssh_endpoint="5.6.7.8:2201", machine_ip=None,
                                               ssh_user="user", host_key="ssh-ed25519 HK")
    target = Boat(api).ssh(ID, "ssh-ed25519 AAAA me")
    assert (target.host, target.port, target.user) == ("5.6.7.8", 2201, "user")
    assert api.ssh_key.call_args.args[1].key == "ssh-ed25519 AAAA me"
    api.ssh_key.return_value.ssh_endpoint, api.ssh_key.return_value.machine_ip = None, "1.2.3.4"
    assert Boat(api).ssh(ID, "k").port == 22


def test_git_identity_runs_before_the_agent_on_new_and_existing_boxes():
    identity = GitIdentity("Ian Johnson", "tacoda@hey.com")
    request = create_request(Order(prompt="x", provider="pi", repo="a/b"), identity)
    assert request.setup_script.startswith("git config --global user.name 'Ian Johnson'")
    assert request.setup_script.endswith("git clone https://github.com/a/b.git ~/b")

    api = stub_live_api(state="running")
    Boat(api, identity=identity).dispatch(Order(prompt="go", provider="pi", sandbox="web"))
    assert api.command.call_args.args[1].command.startswith("git config --global")


def test_a_prompt_shows_once_when_boat_sends_it_queued_then_real():
    once, transcript = Queued(), Transcript()
    for update in [Update("ev:qp-1", Line("prompt", "go")),
                   Update("ev:p-1", Line("prompt", "go")),
                   Update("msg:m", Line("response", "ok"), append=True)]:
        transcript.apply(once(update))
    assert transcript.lines() == [Line("prompt", "go"), Line("response", "ok")]


def test_stream_frames_become_updates():
    delta = {"type": "text_delta", "messageId": "m", "text": "hi"}
    assert frame_update(delta) == Update("msg:m", Line("response", "hi"), append=True)
    streamed = {"type": "event", "streamedMessageIds": ["m"],
                "event": {"id": "e", "type": "response", "data": {"content": "hi"}}}
    assert frame_update(streamed) is None  # already shown from the deltas
    prompt = {"type": "event", "event": {"id": "e2", "type": "prompt", "data": {"prompt": "go"}}}
    assert frame_update(prompt) == Update("ev:e2", Line("prompt", "go"))
