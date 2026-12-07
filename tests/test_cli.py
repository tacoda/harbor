import io
import threading

import pytest

from harbor.cli import MAX_PARALLEL, Streams, parser, start_agents
from harbor.core import Order


class FakeBoat:
    def __init__(self, fail_on: str = ""):
        self.orders = []
        self.fail_on = fail_on

    def check(self, order: Order):
        if order.provider not in ("claude", "codex", "pi"):
            raise ValueError(f"unknown provider {order.provider}")

    def start_agent(self, order: Order, auto_stop_seconds=None, env=None):
        self.orders.append(order)
        self.started = auto_stop_seconds, env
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
                            repo="tacoda/harbor")]


def test_prompt_from_stdin_and_from_a_file(tmp_path):
    _, orders, _ = run(["--provider", "pi", "-"], stdin="from stdin\n")
    assert orders[0].prompt == "from stdin"
    (tmp_path / "task.md").write_text("from file")
    _, orders, _ = run(["--provider", "pi", "--prompt-file",
                        str(tmp_path / "task.md")])
    assert orders[0].prompt == "from file"


def test_orders_file_fans_out_with_flags_as_defaults(tmp_path):
    (tmp_path / "issue.md").write_text("issue body")
    (tmp_path / "orders.toml").write_text('''
[[order]]
repo = "tacoda/harbor"
prompt = "first"

[[order]]
provider = "codex"
prompt_file = "issue.md"
''')
    code, orders, _ = run(["--orders", str(tmp_path / "orders.toml"), "--provider", "claude",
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


def test_each_order_gets_its_repos_setup_command(monkeypatch):
    from harbor.config import RepoCommands, Settings
    out, err = io.StringIO(), io.StringIO()
    boat = FakeBoat()
    args = parser().parse_args(["agent", "--repo", "tacoda/harbor", "--provider", "pi", "go"])
    settings = Settings(repo={"tacoda/harbor": RepoCommands("make setup")})
    start_agents(args, lambda: boat, Streams(out=out, err=err, stdin=io.StringIO()), settings)
    assert boat.orders[0].setup == "make setup"


def test_every_agent_gets_the_configs_env_and_snapshot(monkeypatch):
    from harbor.config import Settings
    monkeypatch.setenv("CS_ACCESS_TOKEN", "t")
    boat, err = FakeBoat(), io.StringIO()
    args = parser().parse_args(["agent", "--provider", "pi", "go"])
    settings = Settings(snapshot="base", env=("CS_ACCESS_TOKEN",))
    start_agents(args, lambda: boat, Streams(err=err, stdin=io.StringIO()), settings)
    assert boat.started == (1800, {"CS_ACCESS_TOKEN": "t"})
    assert boat.orders[0].snapshot == "base"


def test_a_missing_env_var_fails_before_any_agent(monkeypatch):
    from harbor.config import Settings
    monkeypatch.delenv("CS_ACCESS_TOKEN", raising=False)
    boat, err = FakeBoat(), io.StringIO()
    args = parser().parse_args(["agent", "--provider", "pi", "go"])
    code = start_agents(args, lambda: boat, Streams(err=err, stdin=io.StringIO()),
                        Settings(env=("CS_ACCESS_TOKEN",)))
    assert code == 2 and boat.orders == [] and "CS_ACCESS_TOKEN" in err.getvalue()


def test_up_to_eight_orders_start_at_once(tmp_path):
    count = MAX_PARALLEL
    barrier = threading.Barrier(count, timeout=2)

    class BarrierBoat(FakeBoat):
        def start_agent(self, order, **kwargs):
            barrier.wait()  # breaks unless all orders are in flight together
            return super().start_agent(order, **kwargs)

    (tmp_path / "orders.toml").write_text(
        "".join(f'[[order]]\nprompt = "task {n}"\n' for n in range(count)))
    code, orders, out = run(["--orders", str(tmp_path / "orders.toml"), "--provider", "pi"],
                            boat=BarrierBoat())
    assert code == 0, out
    assert len(orders) == count


def test_harbor_base_builds_the_image_and_says_so(tmp_path):
    from harbor.cli import build_base
    from harbor.config import Settings

    script = tmp_path / "base.sh"
    script.write_text("make tools\n")

    class BaseBoat:
        def __init__(self):
            self.calls = []

        def build_box(self, script, ttl):
            self.calls.append(("build_box", script))
            return "bx_build"

        def setup_state(self, sandbox_id):
            return "done", ""

        def credential_files(self, sandbox_id):
            return []

        def save_snapshot(self, sandbox_id, name):
            self.calls.append(("save_snapshot", sandbox_id, name))

        def wait_snapshot(self, name):
            from harbor.core import Snapshot
            return Snapshot(name, "ready")

        def delete(self, sandbox_id):
            self.calls.append(("delete", sandbox_id))

    boat = BaseBoat()
    out, err = io.StringIO(), io.StringIO()
    code = build_base(lambda: boat, Settings(base=str(script), snapshot="base"),
                      Streams(out=out, err=err))
    assert code == 0
    assert "base is ready" in out.getvalue()
    assert ("delete", "bx_build") in boat.calls
    assert "base-build" not in out.getvalue()
