import io
from types import SimpleNamespace

import pytest

from harbor.cli import Streams, parser, start_agents, write_config
from harbor.core import Order


class FakeBoat:
    def __init__(self, fail_on: str = ""):
        self.orders = []
        self.fail_on = fail_on

    def check(self, order: Order):
        if order.provider not in ("claude", "codex", "pi"):
            raise ValueError(f"unknown provider {order.provider}")

    def snapshots(self):
        return [SimpleNamespace(name="base", status="ready")]

    def start_agent(self, order: Order, auto_stop=None):
        self.orders.append(order)
        if order.prompt == self.fail_on:
            raise RuntimeError("Setup failed: auth")
        return "bx_23456789", "c1"


def run(argv, stdin="", boat=None):
    boat = boat or FakeBoat()
    out, err = io.StringIO(), io.StringIO()
    args = parser().parse_args(["agent", *argv])
    code = start_agents(args, lambda: boat, Streams(out=out, err=err, stdin=io.StringIO(stdin)))
    return code, boat.orders, out.getvalue() + err.getvalue()


def test_flags_make_one_order():
    code, orders, out = run(["--repo", "tacoda/harbor", "--provider", "codex",
                             "--model", "gpt-5", "fix it"])
    assert code == 0 and "ok    bx_23456789" in out
    assert orders == [Order(prompt="fix it", provider="codex", model="gpt-5",
                            repo="tacoda/harbor", snapshot="base")]


def test_prompt_from_stdin_and_from_a_file(tmp_path):
    _, orders, _ = run(["--provider", "pi", "-"], stdin="from stdin\n")
    assert orders[0].prompt == "from stdin"
    (tmp_path / "task.md").write_text("from file")
    _, orders, _ = run(["--provider", "pi", "--prompt-file",
                        str(tmp_path / "task.md")])
    assert orders[0].prompt == "from file"


def test_orders_file_fans_out_with_flags_as_defaults(tmp_path):
    (tmp_path / "issue.md").write_text("issue body")
    (tmp_path / "sprint.toml").write_text('''
[[order]]
repo = "tacoda/harbor"
prompt = "first"

[[order]]
provider = "codex"
prompt_file = "issue.md"
''')
    code, orders, _ = run(["--orders", str(tmp_path / "sprint.toml"), "--provider", "claude",
                           "--model", "m1"])
    assert code == 0
    first, second = sorted(orders, key=lambda o: o.prompt)
    assert (first.provider, first.model, first.repo) == ("claude", "m1", "tacoda/harbor")
    assert (second.provider, second.prompt) == ("codex", "issue body")


def test_one_failed_order_does_not_stop_the_rest(tmp_path):
    (tmp_path / "o.toml").write_text(
        '[[order]]\nprompt = "bad"\n[[order]]\nprompt = "good"\n')
    code, orders, out = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi"],
                            boat=FakeBoat(fail_on="bad"))
    assert code == 1 and len(orders) == 2
    assert "FAIL  bad: Setup failed: auth" in out and "good" in out


@pytest.mark.parametrize("argv, message", [
    (["--provider", "pi"], "needs a prompt"),
    (["x"], "needs a provider"),
    (["--provider", "gpt", "x"], "provider"),
    (["--provider", "pi", "--repo", "not a repo", "x"], "owner/name"),
])
def test_bad_input_fails_before_any_agent(argv, message):
    code, orders, out = run(argv)
    assert code == 2 and orders == [] and message in out


def test_unknown_keys_in_an_order_file_are_rejected(tmp_path):
    (tmp_path / "o.toml").write_text('[[order]]\nprompt = "a"\nsandbox = "x"\n')
    code, _, out = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi"])
    assert code == 2 and "sandbox" in out


def test_quitting_does_not_wait_for_a_stuck_thread():
    import threading
    import time

    from textual import work
    from textual.app import App

    from harbor.cli import run_tui

    release = threading.Event()

    class Stuck(App):
        def on_mount(self):
            self.wait_forever()
            self.set_timer(0.2, self.exit)

        @work(thread=True)
        def wait_forever(self):
            release.wait()  # like a stream blocked in a network read

    app, codes = Stuck(), []
    app.run_async = lambda: App.run_async(app, headless=True)
    started = time.monotonic()
    run_tui(app, exit_process=codes.append)
    release.set()
    assert codes == [0] and time.monotonic() - started < 5


def test_snapshot_comes_from_the_flag_or_the_order_file(tmp_path):
    _, orders, _ = run(["--provider", "pi", "--snapshot", "base", "go"])
    assert orders[0].snapshot == "base"
    (tmp_path / "o.toml").write_text('[[order]]\nprompt = "a"\nsnapshot = "tools"\n')
    _, orders, _ = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi",
                        "--snapshot", "base"])
    assert orders[0].snapshot == "tools"


def test_a_bad_snapshot_name_fails_before_any_agent():
    code, orders, out = run(["--provider", "pi", "--snapshot", "My Base", "go"])
    assert code == 2 and orders == [] and "lowercase letters" in out


def test_each_order_gets_its_repos_setup_command(monkeypatch):
    from harbor.config import RepoCommands, Settings
    out, err = io.StringIO(), io.StringIO()
    boat = FakeBoat()
    args = parser().parse_args(["agent", "--repo", "tacoda/harbor", "--provider", "pi", "go"])
    settings = Settings(repo={"tacoda/harbor": RepoCommands("make setup")})
    start_agents(args, lambda: boat, Streams(out=out, err=err, stdin=io.StringIO()), settings)
    assert boat.orders[0].setup == "make setup"


def test_agents_start_from_the_latest_base_unless_told_otherwise():
    _, orders, _ = run(["--provider", "pi", "go"])
    assert orders[0].snapshot == "base"


def test_init_asks_for_the_key_and_writes_the_config(tmp_path):
    path, err = tmp_path / "config.toml", io.StringIO()
    assert write_config(path, ask=lambda _: " k ", err=err) == 0
    assert path.read_text() == 'api_key = "k"\n'
    assert write_config(path, ask=lambda _: "other", err=err) == 1
    assert "already exists" in err.getvalue()


def test_init_writes_nothing_without_a_key(tmp_path):
    path = tmp_path / "config.toml"
    assert write_config(path, ask=lambda _: "", err=io.StringIO()) == 1
    assert not path.exists()
