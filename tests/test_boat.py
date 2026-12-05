from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import create_autospec

import pytest
from boat_sdk.api.boat_api import BoatApi
from boat_sdk.models.sandbox_environment import SandboxEnvironment
from boat_sdk.models.sandbox_event import SandboxEvent
from boat_sdk.models.saved_snapshot import SavedSnapshot

from harbor.boat import Boat, LiveLink, to_line
from harbor.core import (
    Agent,
    Box,
    Environment,
    GitIdentity,
    Line,
    Order,
    OtelExport,
    Snapshot,
    Webhook,
    parse_repo,
    snapshot_name_problem,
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


# Snapshots

SAVED = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def snapshot_model(name="base", status="ready", **extra):
    return SavedSnapshot(name=name, status=status, source_sandbox_id=ID, size_bytes=2048,
                         created_at=SAVED, **extra)


def test_snapshots_come_back_as_harbor_types():
    api = fake_api()
    api.list_saved_snapshots.return_value.snapshots = [
        snapshot_model(), snapshot_model("old", "failed", error="disk full")]
    assert Boat(api).snapshots() == [Snapshot("base", "ready", ID, 2048, None, SAVED),
                                     Snapshot("old", "failed", ID, 2048, "disk full", SAVED)]


def test_save_snapshot_freezes_the_sandbox_under_a_name():
    api = fake_api()
    Boat(api).save_snapshot(ID, "base")
    request = api.save_saved_snapshot.call_args.kwargs["saved_snapshot_save_request"]
    assert (request.sandbox_id, request.name) == (ID, "base")


def test_one_snapshot_is_read_by_name_and_deleted_by_name():
    api = fake_api()
    api.get_saved_snapshot.return_value = snapshot_model(status="saving")
    boat = Boat(api)
    assert boat.snapshot("base").status == "saving"
    boat.delete_snapshot("base")
    api.delete_saved_snapshot.assert_called_once_with("base")


@pytest.mark.parametrize("name", ["base", "py-3-12", "a" * 63])
def test_good_snapshot_names(name):
    assert snapshot_name_problem(name) is None


@pytest.mark.parametrize("name", ["", "Base", "my base", "under_score", "a" * 64])
def test_bad_snapshot_names_say_why(name):
    assert "lowercase letters, digits, or dashes" in snapshot_name_problem(name)


def test_an_agent_starts_from_a_snapshot_and_remembers_it():
    api = stub_api()
    order = Order(prompt="Fix it", provider="claude", snapshot="base")
    Boat(api).start_agent(order)
    assert api.create.call_args.kwargs["create_sandbox_request"].var_from == "base"
    assert api.update.call_args.args[1].labels["harbor/snapshot"] == "base"


def test_an_agent_without_a_snapshot_starts_from_nothing():
    api = stub_api()
    Boat(api).start_agent(Order(prompt="Fix it", provider="claude"))
    assert api.create.call_args.kwargs["create_sandbox_request"].var_from is None


def test_wait_snapshot_checks_until_the_save_settles():
    api = fake_api()
    api.get_saved_snapshot.side_effect = [snapshot_model(status="saving"),
                                          snapshot_model(status="ready")]
    assert Boat(api).wait_snapshot("base", poll=0).status == "ready"
    assert api.get_saved_snapshot.call_count == 2


def test_wait_snapshot_gives_up_after_its_timeout():
    api = fake_api()
    api.get_saved_snapshot.return_value = snapshot_model(status="saving")
    with pytest.raises(TimeoutError, match="base"):
        Boat(api).wait_snapshot("base", poll=0, timeout=0)


# Environments

ENV_ID = "00000000-0000-4000-8000-0000000000e1"


def environment_model(**extra):
    versions = [{"id": f"00000000-0000-4000-8000-00000000000{n}", "version_number": n,
                 "sandbox_count": count, "created_at": SAVED} for n, count in ((1, 1), (2, 3))]
    fields = {"id": ENV_ID, "name": "tools", "is_default": False, "latest_version_id": "00000000-0000-4000-8000-000000000002",
              "latest_version_number": 2, "safe_for_third_parties": False,
              "pass_github": True, "pass_secrets": True, "pass_sandbox_credentials": False,
              "pass_agents_credentials": True,
              "env_contents": "# keys\nexport OPENAI_API_KEY=sk-secret\nRTK_MODE=lean\n\n",
              "secret_files": [{"path": ".npmrc", "contents": "//token=hidden"}],
              "selected_repositories": [], "access": None, "network": None,
              "versions": versions}
    return SandboxEnvironment.model_validate({**fields, **extra}, by_name=True)


def test_environments_keep_only_names_never_values():
    api = fake_api()
    api.environments.return_value.environments = [environment_model()]
    [env] = Boat(api).environments()
    assert env == Environment(ENV_ID, "tools", default=False, version=2, sandboxes=4,
                              passes=("github", "secrets", "agent credentials"),
                              variables=("OPENAI_API_KEY", "RTK_MODE"), files=(".npmrc",))
    assert "sk-secret" not in repr(env) and "hidden" not in repr(env)


def test_a_safe_environment_passes_nothing():
    api = fake_api()
    api.environments.return_value.environments = [environment_model(safe_for_third_parties=True)]
    assert Boat(api).environments()[0].passes == ()


def test_environment_variables_and_secret_files_are_set_and_removed_one_at_a_time():
    api = fake_api()
    boat = Boat(api)
    boat.set_variable(ENV_ID, "RTK_MODE", "lean")
    boat.delete_variable(ENV_ID, "RTK_MODE")
    boat.set_secret_file(ENV_ID, ".npmrc", "//token=x")
    boat.delete_secret_file(ENV_ID, ".npmrc")
    assert api.set_environment_var.call_args.kwargs["set_environment_var_request"].value == "lean"
    api.delete_environment_var.assert_called_once_with(ENV_ID, "RTK_MODE")
    request = api.set_environment_secret_file.call_args.kwargs["set_environment_secret_file_request"]
    assert (request.path, request.contents) == (".npmrc", "//token=x")
    api.delete_environment_secret_file.assert_called_once_with(".npmrc", ENV_ID)


def test_environments_are_created_safe_unless_asked_and_can_be_flipped():
    api = fake_api()
    boat = Boat(api)
    boat.create_environment("tools", safe=False)
    assert api.create_environment.call_args.kwargs[
        "create_sandbox_environment_request"].safe_for_third_parties is False
    boat.set_safe(ENV_ID, True)
    assert api.update_environment.call_args.args[1].safe_for_third_parties is True
    boat.delete_environment(ENV_ID)
    api.delete_environment.assert_called_once_with(ENV_ID)


def test_upgrade_says_how_many_sandboxes_moved_and_failed():
    api = fake_api()
    api.upgrade_environment.return_value = SimpleNamespace(upgraded=3, failed=1)
    assert Boat(api).upgrade_environment(ENV_ID) == (3, 1)


def test_an_agent_joins_the_environment_its_order_names():
    api = stub_api()
    Boat(api).start_agent(Order(prompt="Fix it", provider="claude", environment="tools"))
    assert api.create.call_args.kwargs["create_sandbox_request"].environment == "tools"
    assert api.update.call_args.args[1].labels["harbor/environment"] == "tools"


# Live events: one webhook and the OTel export, pointed at Harbor's tunnel

TUNNEL = "https://calm-otter-12.trycloudflare.com"


def live_api(telemetry=None):
    api = fake_api()
    api.list_webhooks.return_value.webhooks = [
        SimpleNamespace(id="wh_old", name="harbor-live"), SimpleNamespace(id="wh_mine", name="ci")]
    api.create_webhook.return_value = SimpleNamespace(
        webhook=SimpleNamespace(id="wh_new"), secret="whsec_new")
    api.get_telemetry.return_value.telemetry = telemetry
    return api


def test_connect_live_replaces_harbors_old_webhook_and_sets_otel_with_a_token():
    api = live_api()
    link = Boat(api).connect_live(TUNNEL, "t0k")
    assert link == LiveLink("wh_new", "whsec_new", otel=True)
    api.delete_webhook.assert_called_once_with("wh_old")  # never the user's own "ci"
    request = api.create_webhook.call_args.kwargs["webhook_create_request"]
    assert (request.name, request.url) == ("harbor-live", f"{TUNNEL}/webhook")
    assert len(request.events) == 6
    otel = api.set_telemetry.call_args.kwargs["telemetry_set_request"]
    assert (otel.endpoint, otel.headers) == (TUNNEL, {"Authorization": "Bearer t0k"})


def test_connect_live_never_replaces_an_otel_export_harbor_did_not_set():
    api = live_api(SimpleNamespace(endpoint="https://otlp.datadoghq.com"))
    link = Boat(api).connect_live(TUNNEL, "t0k")
    assert not link.otel and "otlp.datadoghq.com" in link.note
    api.set_telemetry.assert_not_called()


def test_connect_live_replaces_an_otel_export_from_an_old_harbor_tunnel():
    api = live_api(SimpleNamespace(endpoint="https://old-run-1.trycloudflare.com"))
    assert Boat(api).connect_live(TUNNEL, "t0k").otel
    api.set_telemetry.assert_called_once()


def test_without_account_admin_the_webhook_still_works():
    api = live_api()
    api.get_telemetry.side_effect = RuntimeError("needs account.admin")
    link = Boat(api).connect_live(TUNNEL, "t0k")
    assert link.webhook_id == "wh_new" and not link.otel and "account.admin" in link.note


def test_disconnect_live_removes_what_connect_made():
    api = fake_api()
    Boat(api).disconnect_live(LiveLink("wh_new", "whsec_new", otel=True))
    api.delete_webhook.assert_called_once_with("wh_new")
    api.delete_telemetry.assert_called_once_with()
    api = fake_api()
    Boat(api).disconnect_live(LiveLink("wh_new", "whsec_new", otel=False))
    api.delete_telemetry.assert_not_called()


# Webhooks and the OTel export, managed by hand


def test_webhooks_come_back_with_how_many_events_they_get():
    api = fake_api()
    api.list_webhooks.return_value.webhooks = [SimpleNamespace(
        id="wh_1", name="ci", url="https://ci.example.com/boat", events=["sandbox.error"])]
    assert Boat(api).webhooks() == [Webhook("wh_1", "ci", "https://ci.example.com/boat", 1)]


def test_adding_or_rotating_a_webhook_returns_its_secret_once():
    api = fake_api()
    api.create_webhook.return_value = SimpleNamespace(webhook=SimpleNamespace(id="wh_2"),
                                                      secret="whsec_a")
    api.rotate_webhook_signing_secret.return_value = SimpleNamespace(secret="whsec_b")
    boat = Boat(api)
    assert boat.add_webhook("ci", "https://ci.example.com/boat") == "whsec_a"
    assert len(api.create_webhook.call_args.kwargs["webhook_create_request"].events) == 6
    assert boat.rotate_webhook("wh_2") == "whsec_b"


def test_the_otel_export_shows_its_endpoint_and_last_error_never_its_headers():
    api = fake_api()
    api.get_telemetry.return_value.telemetry = SimpleNamespace(
        endpoint="https://otlp.example.com", headers=["dd-api-key"], last_export_at=SAVED,
        last_error=SimpleNamespace(message="401 from collector", status=401, at=SAVED))
    assert Boat(api).telemetry() == OtelExport("https://otlp.example.com", SAVED,
                                               "401 from collector")
    api.get_telemetry.return_value.telemetry = None
    assert Boat(api).telemetry() is None


def test_setting_the_otel_export_sends_its_headers_and_returns_the_test_result():
    api = fake_api()
    api.set_telemetry.return_value.test = SimpleNamespace(ok=False, status=403, message="denied")
    answer = Boat(api).set_telemetry("https://otlp.example.com", {"dd-api-key": "k"})
    assert answer == "Test export failed: 403 denied"
    request = api.set_telemetry.call_args.kwargs["telemetry_set_request"]
    assert request.headers == {"dd-api-key": "k"}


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


def test_evidence_runs_the_repos_command_on_the_desktop_while_recording():
    api = stub_api()
    folder = Boat(api).evidence(ID, "~/harbor", "make evidence", "20261205-120000")
    script = api.command.call_args.args[1].command
    assert folder == "~/harbor-evidence/20261205-120000"
    assert "cd ~/harbor" in script and "( make evidence )" in script
    assert "export DISPLAY=:0 EVIDENCE_DIR=" in script
    assert script.index("ascii-record-desktop start") < script.index("make evidence")
    assert script.index("make evidence") < script.rindex("ascii-record-desktop stop")


def test_evidence_files_show_as_artifacts():
    api = stub_api()
    api.command.return_value = SimpleNamespace(actual_instance=SimpleNamespace(
        success=True, stderr="", stdout_truncated=False,
        stdout="evidence\t/home/user/harbor-evidence/x/run.mp4\n"
               "image\t/home/user/harbor-evidence/x/screen.png\n"))
    found = Boat(api).artifacts(ID)
    assert [(a.kind, a.title) for a in found] == [("evidence", "harbor-evidence/x/run.mp4"),
                                                  ("image", "harbor-evidence/x/screen.png")]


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
