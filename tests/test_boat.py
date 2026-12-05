from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.models.sandbox_event import SandboxEvent

from harbor.boat import Boat, Queued, frame_update, to_line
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


def test_start_agent_starts_a_stopped_boat_clones_and_prompts():
    api = stub_live_api()
    order = Order(prompt="go", provider="pi", repo="tacoda/harbor", boat="web")
    assert Boat(api).start_agent(order) == (ID, "c2")
    api.create.assert_not_called()
    api.resume.assert_called_once_with(ID)
    command = api.command.call_args.args[1].command.removeprefix("# harbor\n")
    assert command.startswith("[ -d ~/harbor ] || gh repo clone tacoda/harbor ~/harbor")


def test_start_agent_on_a_running_boat_skips_start():
    api = stub_live_api(state="running")
    Boat(api).start_agent(Order(prompt="go", provider="pi", boat="web"))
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


def test_git_identity_and_clone_run_before_the_agent():
    identity = GitIdentity("Ian Johnson", "tacoda@hey.com")
    api = stub_live_api(state="running")
    Boat(api, identity=identity).start_agent(Order(prompt="go", provider="pi", repo="a/b",
                                                   boat="web"))
    script = api.command.call_args.args[1].command.removeprefix("# harbor\n")
    assert script.startswith("git config --global user.name 'Ian Johnson'")
    assert script.endswith("git clone https://github.com/a/b.git ~/b")


def test_start_agent_needs_a_boat():
    with pytest.raises(ValueError, match="needs a boat"):
        Boat(fake_api()).start_agent(Order(prompt="go", provider="pi"))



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


def event(kind, **data):
    return SandboxEvent(type=kind, data=data)


def test_tool_calls_show_as_tool_lines_not_as_the_word_response():
    tools = [{"use": {"name": "Read", "input": {"file_path": "/home/user/caml"}}},
             {"use": {"name": "Grep", "input": {"path": "/home/user/caml", "pattern": "README*"}}}]
    assert to_line(event("response", content="", tools=tools)) == Line(
        "tool", "⚙ Read · /home/user/caml\n⚙ Grep · /home/user/caml · README*")
    assert to_line(event("response", content="It parses TOML.")) == Line(
        "response", "It parses TOML.")


def test_a_failed_prompt_says_why():
    line = to_line(event("prompt", prompt="Describe it", status="failed", error="no credits"))
    assert line == Line("error", "Describe it\n✗ failed: no credits")


def test_the_task_starts_with_your_words_then_the_repo_note():
    task = Order(prompt="Describe it", provider="pi", repo="tacoda/caml").task()
    assert task == "Describe it\n\n(The repository tacoda/caml is cloned at ~/caml.)"


def test_diff_says_when_boat_cut_the_output():
    api = fake_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stdout="+a", stderr="", stdout_truncated=True))
    assert Boat(api).diff(ID) == "+a\n… (Boat cut the output short)"


def test_diff_lines_are_colored_by_kind():
    from harbor.artifacts_pane import diff_line
    styles = [str(diff_line(text).style) for text in ("### repo", "+x", "-y", "@@ 1", "ctx")]
    assert styles == ["bold magenta", "green", "red", "cyan", ""]


def test_artifacts_list_changed_repos_files_and_images_once():
    api = fake_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stderr="", stdout_truncated=False,
        stdout="diff\t/home/user/harbor\nfile\t/home/user/harbor/a.py\n"
               "file\t/home/user/harbor/shot.png\nimage\t/home/user/harbor/shot.png\n"))
    assert [(a.kind, a.title) for a in Boat(api).artifacts(ID)] == [
        ("diff", "harbor"), ("file", "harbor/a.py"), ("image", "harbor/shot.png")]


def test_diff_can_target_one_repo():
    api = fake_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stdout="", stderr="", stdout_truncated=False))
    Boat(api).diff(ID, "/home/user/my repo")
    assert "for d in '/home/user/my repo/'; do" in api.command.call_args.args[1].command


def test_commands_log_leaves_out_harbors_own_and_keeps_one_line_each():
    from datetime import datetime
    api = fake_api()
    at = datetime(2026, 12, 4, 12, 0)
    api.command_history.return_value.commands = [
        SimpleNamespace(command="npm test\n--watch", started_at=at, exit_code=1),
        SimpleNamespace(command="# harbor\nfor d in ~/*/", started_at=at, exit_code=0)]
    assert Boat(api).commands(ID) == "12:00:00  exit 1  npm test …"


def test_boat_errors_show_boats_message_not_the_http_dump():
    from harbor.core import error_text
    error = SimpleNamespace(status=403, body='{"message": "Saved snapshots are not available during the free trial."}')
    assert error_text(error) == "Saved snapshots are not available during the free trial. (403)"
    assert error_text(ValueError("plain")) == "plain"
