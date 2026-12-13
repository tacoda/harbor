from datetime import datetime
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.models.sandbox_event import SandboxEvent

from harbor.boat import (
    HARBOR_MARK,
    TOOL_PATH,
    TOOL_PATH_EXTRA,
    Boat,
    LiveLink,
    credential_check_command,
    issue,
    to_line,
)
from harbor.core import (
    Agent,
    Box,
    GitIdentity,
    Line,
    Order,
    parse_repo,
)

ID = "bx_23456789"


def fake_api():
    """A mock with BoatApi's real signatures, so a wrong parameter name fails."""
    return create_autospec(BoatApi, instance=True)


def test_delete_repeats_the_id_in_the_confirm_header():
    api = fake_api()
    Boat(api).delete(ID)
    api.delete_sandbox.assert_called_once_with(x_ascii_confirm_delete=ID, sandbox_id=ID)


def page(events, cursor=None):
    return SimpleNamespace(events=events, page_info=SimpleNamespace(
        next_cursor=cursor, has_more=cursor is not None))


def test_events_read_the_whole_session_oldest_first_page_by_page():
    api = fake_api()
    api.events.side_effect = [
        page([SandboxEvent(id="e1", type="prompt", data={"prompt": "go\n\n(repo note)"})],
             cursor="c2"),
        page([SandboxEvent(id="e2", type="response", data={"content": "done"})])]
    assert Boat(api).events(ID, "c1") == [("e1", Line("prompt", "go\n\n(repo note)")),
                                          ("e2", Line("response", "done"))]
    first, second = (call.kwargs for call in api.events.call_args_list)
    assert (first["conversation"], first["sort"], first["cursor"]) == ("c1", "asc", None)
    assert second["cursor"] == "c2" and first["limit"] == 200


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


def stub_api(state="ready"):
    api = fake_api()
    api.create.return_value.sandbox.id = ID
    api.get.return_value.sandbox = SimpleNamespace(id=ID, state=state, error=None)
    api.command.return_value = SimpleNamespace(
        actual_instance=SimpleNamespace(success=True, stderr=""))
    api.prompt.return_value.prompt_run.conversation_id = "c2"
    return api


def test_start_agent_makes_its_own_sandbox_then_records_the_agent_in_its_labels():
    identity = GitIdentity("Ian Johnson", "tacoda@hey.com")
    api = stub_api()
    order = Order(prompt="Fix the flaky test", provider="codex", model="gpt-5", repo="a/b")
    assert Boat(api, identity=identity).start_agent(order, 1800) == (ID, "c2")
    request = api.create.call_args.kwargs["create_sandbox_request"]
    assert (request.name, request.ttl_seconds) == ("agent-fix-the-flaky-test", 1800)
    script = api.command.call_args.args[1].command.removeprefix("# harbor\n")
    assert script.startswith("git config --global user.name 'Ian Johnson'")
    assert script.endswith("git clone https://github.com/a/b.git ~/b")
    labels = api.update.call_args.args[1].labels
    assert labels == {"harbor/agent": "c2", "harbor/harness": "codex", "harbor/model": "gpt-5",
                      "harbor/repo": "a/b", "harbor/task": "Fix the flaky test"}


def test_a_sleeping_sandbox_still_knows_its_agent_from_its_labels():
    box = Box(ID, "agent-fix", "archived", live=False,
              labels={"harbor/agent": "c2", "harbor/harness": "codex", "harbor/task": "Fix it"})
    agent = Boat(fake_api()).agent_of(box)
    assert (agent.id, agent.harness, agent.running, agent.preview) == ("c2", "codex", False, "Fix it")
    assert Boat(fake_api()).agent_of(Box(ID, "x", "archived", live=False)) is None


def test_a_running_sandbox_reports_its_agent_live():
    api = stub_api()
    api.conversations.return_value.conversations = [SimpleNamespace(
        id="c9", last_harness="claude", last_model=None, running=True,
        last_prompt_preview="other", prompts=1, last_prompt_at=None), SimpleNamespace(
        id="c2", last_harness="codex", last_model=None, running=True,
        last_prompt_preview="mine", prompts=2, last_prompt_at=None)]
    box = Box(ID, "agent-fix", "ready", live=True, labels={"harbor/agent": "c2"})
    assert Boat(api).agent_of(box).preview == "mine"


def test_wake_starts_a_sleeping_sandbox_and_leaves_a_running_one():
    api = stub_api(state="archived")
    api.get.side_effect = [SimpleNamespace(sandbox=SimpleNamespace(state="archived")),
                           SimpleNamespace(sandbox=SimpleNamespace(state="ready", error=None))]
    Boat(api).wake(ID)
    api.resume.assert_called_once_with(ID)
    api = stub_api(state="running")
    Boat(api).wake(ID)
    api.resume.assert_not_called()


def test_ssh_authorizes_the_key_and_reads_the_endpoint():
    api = fake_api()
    api.ssh_key.return_value = SimpleNamespace(ssh_endpoint="5.6.7.8:2201", machine_ip=None,
                                               ssh_user="user", host_key="ssh-ed25519 HK")
    target = Boat(api).ssh(ID, "ssh-ed25519 AAAA me")
    assert (target.host, target.port, target.user) == ("5.6.7.8", 2201, "user")
    assert api.ssh_key.call_args.args[1].key == "ssh-ed25519 AAAA me"
    api.ssh_key.return_value.ssh_endpoint, api.ssh_key.return_value.machine_ip = None, "1.2.3.4"
    assert Boat(api).ssh(ID, "k").port == 22


def event(kind, **data):
    return SandboxEvent(type=kind, data=data)


def test_tool_calls_show_as_tool_lines_not_as_the_word_response():
    tools = [{"use": {"name": "Read", "input": {"file_path": "/home/user/caml"}}},
             {"use": {"name": "Grep", "input": {"path": "/home/user/caml", "pattern": "README*"}}}]
    assert to_line(event("response", content="", tools=tools)) == Line(
        "tool", "⚙ Read · /home/user/caml\n⚙ Grep · /home/user/caml · README*")
    assert to_line(event("response", content="It parses TOML.")) == Line(
        "response", "It parses TOML.")


def test_tool_calls_show_their_output_under_them():
    tools = [{"use": {"name": "Bash", "input": {"command": "npm test"}},
              "result": {"is_error": False, "content": "12 passed\n0 failed"}},
             {"use": {"name": "Read", "input": {"file_path": "/x"}},
              "result": {"is_error": True, "content": [{"type": "text", "text": "no such file"}]}}]
    assert to_line(event("response", content="", tools=tools), outputs=True) == Line(
        "tool", "⚙ Bash · npm test\n  │ 12 passed\n  │ 0 failed\n⚙ Read · /x\n  ✗ no such file")
    assert to_line(event("response", content="", tools=tools)) == Line(
        "tool", "⚙ Bash · npm test\n⚙ Read · /x")  # the transcript leaves output to the log


def test_json_tool_output_shows_its_text_or_a_short_summary():
    grep = '{"type":"grep_result","pending":false,"content":"/a/README.md\\n/b/README.md"}'
    read = '{"type":"file_content","fileName":"README.md","lines":[{"number":null}]}'
    tools = [{"use": {"name": "Grep", "input": {"pattern": "README*"}}, "result": {"content": grep}},
             {"use": {"name": "Read", "input": {"file_path": "/x"}}, "result": {"content": read}}]
    assert to_line(event("response", content="", tools=tools), outputs=True).text == (
        "⚙ Grep · README*\n  │ /a/README.md\n  │ /b/README.md\n"
        "⚙ Read · /x\n  │ file_content: README.md")


def test_long_tool_output_is_cut_with_a_count_of_what_was_left_out():
    tools = [{"use": {"name": "Bash", "input": {"command": "ls"}},
              "result": {"content": "\n".join(f"f{n}" for n in range(30))}}]
    text = to_line(event("response", content="", tools=tools), outputs=True).text
    assert "  │ f11" in text and "f12" not in text and "… 18 more lines" in text


def test_other_events_show_their_data():
    assert to_line(event("usage_limit", message="out of credits")) == Line(
        "info", "usage_limit: message=out of credits")
    assert to_line(event("compaction_complete")) == Line("info", "compaction_complete")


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


def test_artifacts_list_documents_and_keep_changed_files_first():
    api = fake_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stderr="", stdout_truncated=False,
        stdout="diff\t/home/user/harbor\n"
               "file\t/home/user/harbor/report.md\n"
               "document\t/home/user/harbor/report.md\n"
               "document\t/home/user/Downloads/report.pdf\n"))
    assert [(a.kind, a.title) for a in Boat(api).artifacts(ID)] == [
        ("diff", "harbor"), ("file", "harbor/report.md"),
        ("document", "Downloads/report.pdf")]


def test_diff_can_target_one_repo():
    api = fake_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stdout="", stderr="", stdout_truncated=False))
    Boat(api).diff(ID, "/home/user/my repo")
    assert "for d in '/home/user/my repo/'; do" in api.command.call_args.args[1].command


def test_commands_log_leaves_out_harbors_own_and_keeps_one_line_each():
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


def test_results_are_every_reply_with_text_newest_first():
    api = fake_api()
    api.events.return_value = SimpleNamespace(events=[
        SandboxEvent(type="response", timestamp=1796427042470, data={"content": "second"}),
        SandboxEvent(type="response", timestamp=1796427000000, data={"content": "", "tools": []}),
        SandboxEvent(type="response", timestamp=None, data={"content": "first"})])
    results = Boat(api).results(ID, "c1")
    assert [r.text for r in results] == ["second", "first"]
    assert results[0].at.year == 2026 and results[1].at is None
    assert api.events.call_args.kwargs["type"] == "response"


# Building a sandbox from a snapshot, with the tool PATH and forwarded env

def test_the_create_carries_the_tool_path_the_env_and_the_order_snapshot():
    api = stub_api()
    order = Order(prompt="Fix it", provider="claude", repo="a/b", snapshot="base")
    Boat(api).start_agent(order, env={"CS_ACCESS_TOKEN": "t"})
    request = api.create.call_args.kwargs["create_sandbox_request"]
    assert request.var_from == "base"
    assert request.env["PATH"] == f"{TOOL_PATH}:{TOOL_PATH_EXTRA}"
    assert request.env["CS_ACCESS_TOKEN"] == "t"
    scripts = [c.args[1].command.removeprefix("# harbor\n") for c in api.command.call_args_list]
    assert "git clone" in scripts[0]  # the repo's clone is the only script Harbor runs


def test_a_failed_prepare_is_recorded_on_the_sandbox_so_it_shows_as_an_issue():
    api = stub_api()
    api.command.return_value.actual_instance = SimpleNamespace(success=False, stderr="no gh")
    with pytest.raises(RuntimeError, match="Setup failed: no gh"):
        Boat(api).start_agent(Order(prompt="Fix it", provider="claude", repo="a/b"))
    labels = api.update.call_args.args[1].labels
    assert labels["harbor/error"] == "Setup failed: no gh" and labels["harbor/task"] == "Fix it"
    sandbox = SimpleNamespace(state="ready", error=None, health="ok", health_reason=None,
                              setup_status=None, setup_error=None, labels=labels)
    assert issue(sandbox) == "Setup failed: no gh"


def test_an_agent_with_no_env_config_sends_just_the_tool_path():
    api = stub_api()
    Boat(api).start_agent(Order(prompt="Fix it", provider="claude"))
    request = api.create.call_args.kwargs["create_sandbox_request"]
    assert request.env == {"PATH": f"{TOOL_PATH}:{TOOL_PATH_EXTRA}"}
    assert api.command.call_count == 0  # no repo, no repo setup: nothing to run


# Live events: one webhook, pointed at Harbor's tunnel

TUNNEL = "https://calm-otter-12.trycloudflare.com"


def test_connect_live_replaces_harbors_old_webhook_and_never_the_users():
    api = fake_api()
    api.list_webhooks.return_value.webhooks = [
        SimpleNamespace(id="wh_old", name="harbor-live"), SimpleNamespace(id="wh_mine", name="ci")]
    api.create_webhook.return_value = SimpleNamespace(
        webhook=SimpleNamespace(id="wh_new"), secret="whsec_new")
    assert Boat(api).connect_live(TUNNEL) == LiveLink("wh_new", "whsec_new")
    api.delete_webhook.assert_called_once_with("wh_old")
    request = api.create_webhook.call_args.kwargs["webhook_create_request"]
    assert (request.name, request.url) == ("harbor-live", f"{TUNNEL}/webhook")
    assert len(request.events) == 6


def test_disconnect_live_removes_the_webhook_connect_made():
    api = fake_api()
    Boat(api).disconnect_live(LiveLink("wh_new", "whsec_new"))
    api.delete_webhook.assert_called_once_with("wh_new")


def test_a_repos_setup_command_runs_in_its_folder_after_the_clone():
    api = stub_api()
    order = Order(prompt="Fix it", provider="claude", repo="a/b", setup="make setup")
    Boat(api).start_agent(order)
    script = api.command.call_args.args[1].command
    assert script.endswith("git clone https://github.com/a/b.git ~/b && cd ~/b && make setup")


def test_serve_starts_the_command_once_in_the_background_and_hosts_its_port_with_a_token():
    api = fake_api()
    api.host_port.return_value.url = "https://bx-8000.on.boat.dev/?_token=t"
    url = Boat(api).serve(ID, "~/harbor", "make serve", 8000)
    assert url == "https://bx-8000.on.boat.dev/?_token=t"
    request = api.command.call_args.args[1]
    assert request.detached and "/dev/tcp/127.0.0.1/8000" in request.command
    assert "cd ~/harbor && make serve" in request.command
    hosted = api.host_port.call_args.kwargs["host_port_request"]
    assert (hosted.port, hosted.localhost) == (8000, True) and not hosted.public  # token-gated


def test_follow_streams_text_as_it_is_written_then_the_stored_event_replaces_it(monkeypatch):
    frames = [{"type": "text_delta", "messageId": "m1", "text": "Hel"},
              {"type": "text_delta", "messageId": "m1", "text": "lo"},
              {"type": "event", "streamedMessageIds": ["m1"],
               "event": {"id": "e3", "type": "response", "data": {"content": "Hello"}}},
              {"type": "event", "event": {"id": "e4", "type": "response", "data": {
                  "content": "", "tools": [{"use": {"name": "Bash", "input": {"command": "ls"}}}]}}}]
    seen = {}
    def fake_stream(api, sandbox_id, conversation=None, **kwargs):
        seen.update(sandbox=sandbox_id, conversation=conversation)
        return iter(frames)
    monkeypatch.setattr("harbor.boat.stream_events", fake_stream)
    assert list(Boat(fake_api()).follow(ID, "c1")) == [
        ("msg:m1", Line("response", "Hel"), ()), ("msg:m1", Line("response", "Hello"), ()),
        ("e3", Line("response", "Hello"), ("msg:m1",)), ("e4", Line("tool", "⚙ Bash · ls"), ())]
    assert seen == {"sandbox": ID, "conversation": "c1"}


def test_sandbox_events_are_the_ones_outside_any_conversation():
    api = fake_api()
    api.events.return_value = page([
        SandboxEvent(id="a", type="prompt", conversation_id="c1", timestamp=1780347055370,
                     data={"prompt": "go"}),
        SandboxEvent(id="b", type="sandbox.ready", timestamp=1780347055370, data={"state": "ready"})])
    [line] = Boat(api).sandbox_events(ID)
    assert line.endswith("sandbox.ready  state=ready")


def test_skill_and_subagent_calls_show_what_they_run():
    tools = [{"use": {"name": "Skill", "input": {"skill": "nw-deliver", "args": "x"}}},
             {"use": {"name": "Task", "input": {"subagent_type": "nw-software-crafter",
                                                "description": "Implement step 2"}}}]
    assert to_line(event("response", content="", tools=tools)).text == (
        "⚙ Skill · nw-deliver\n⚙ Task · nw-software-crafter · Implement step 2")


# The base image

def build_api(state="ready", setup_status="done", setup_error=""):
    api = stub_api(state)
    api.get.return_value.sandbox = SimpleNamespace(
        id=ID, state=state, error=None, setup_status=setup_status, setup_error=setup_error)
    api.list_saved_snapshots.return_value.snapshots = []
    api.get_saved_snapshot.return_value = SimpleNamespace(
        name="base", status="ready", source_sandbox_id=ID, size_bytes=1400000000,
        error=None, created_at=None)
    return api


def test_build_box_makes_an_agentless_sandbox_with_the_script_and_the_tool_path():
    api = build_api()
    Boat(api).build_box("make tools", 1800)
    request = api.create.call_args.kwargs["create_sandbox_request"]
    assert (request.name, request.labels) == ("base-build", {"harbor/base": "building"})
    assert request.setup_script == "make tools"
    assert request.env["PATH"] == f"{TOOL_PATH}:{TOOL_PATH_EXTRA}"
    assert request.ttl_seconds == 1800


def test_setup_state_reports_status_and_error():
    assert Boat(build_api(setup_status="running")).setup_state(ID) == ("running", "")
    assert Boat(build_api(setup_status="failed", setup_error="no gh")).setup_state(ID) == (
        "failed", "no gh")


def test_credential_files_list_what_the_disk_holds():
    api = build_api()
    api.command.return_value.actual_instance.stdout = ".aws/credentials\n"
    assert Boat(api).credential_files(ID) == [".aws/credentials"]
    script = api.command.call_args.args[1].command
    assert ".aws/credentials" in script and ".claude/.credentials.json" in script


def test_the_credential_check_reports_only_secret_bearing_files(tmp_path):
    """A miss never fails the check, and a config file without a token is not a secret."""
    import subprocess
    command = credential_check_command().replace(HARBOR_MARK + "\n", "")

    def check():
        return subprocess.run(["bash", "-c", command], capture_output=True, text=True,
                              check=False,
                              env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})

    assert check().stdout == ""
    (tmp_path / ".npmrc").write_text("prefix=~/.local")
    (tmp_path / ".config" / "gh").mkdir(parents=True)
    (tmp_path / ".config" / "gh" / "hosts.yml").write_text("github.com:\n  user: tacoda")
    assert check().stdout == ""  # configs without tokens pass, gh's hosts.yml included
    (tmp_path / ".npmrc").write_text("//registry.npmjs.org/:_authToken=tok")
    assert check().stdout == ".npmrc\n"
    (tmp_path / ".aws").mkdir()
    (tmp_path / ".aws" / "credentials").write_text("[default]")
    assert check().stdout == (".aws/credentials\n.npmrc\n")
