import io

import pytest

from harbor.cli import Streams, dispatch, parser
from harbor.core import Order


class FakeBoat:
    def __init__(self, fail_on: str = ""):
        self.orders = []
        self.fail_on = fail_on

    def check(self, order: Order):
        if order.provider not in ("claude", "codex", "pi"):
            raise ValueError(f"unknown provider {order.provider}")

    def dispatch(self, order: Order):
        self.orders.append(order)
        if order.name and order.name == self.fail_on:
            raise RuntimeError("Repo clone failed: auth")
        return "bx_23456789", "c1"


class FakeWorkspace:
    def __init__(self, name, backend):
        self.name = name
        self.backend = backend

    def connect(self):
        return self.backend


def run(argv, stdin="", boat=None, workspaces=None):
    boat = boat or FakeBoat()
    out, err = io.StringIO(), io.StringIO()
    args = parser().parse_args(["dispatch", *argv])
    spaces = workspaces or [FakeWorkspace("tacoda", boat)]
    code = dispatch(args, spaces, Streams(out=out, err=err, stdin=io.StringIO(stdin)))
    return code, boat.orders, out.getvalue() + err.getvalue()


def test_flags_make_one_order(monkeypatch):
    monkeypatch.setenv("GH_TOKEN", "secret")
    code, orders, out = run(["--repo", "tacoda/harbor", "--provider", "codex", "--model", "gpt-5",
                             "--snapshot", "base", "--env", "A=1", "--env", "GH_TOKEN", "fix it"])
    assert code == 0 and "ok    bx_23456789" in out
    assert orders == [Order(prompt="fix it", provider="codex", model="gpt-5",
                            repo="tacoda/harbor", snapshot="base",
                            env={"A": "1", "GH_TOKEN": "secret"})]


def test_prompt_from_stdin_and_from_a_file(tmp_path):
    _, orders, _ = run(["--provider", "pi", "-"], stdin="from stdin\n")
    assert orders[0].prompt == "from stdin"
    (tmp_path / "task.md").write_text("from file")
    _, orders, _ = run(["--provider", "pi", "--prompt-file", str(tmp_path / "task.md")])
    assert orders[0].prompt == "from file"


def test_sandbox_flag_targets_an_existing_sandbox():
    _, orders, _ = run(["--provider", "pi", "--sandbox", "web", "--repo", "a/b", "go"])
    assert orders == [Order(prompt="go", provider="pi", repo="a/b", sandbox="web")]


def test_put_reads_local_bytes(tmp_path):
    (tmp_path / "npmrc").write_bytes(b"token=1")
    _, orders, _ = run(["--provider", "pi", "--put", f"/home/user/.npmrc={tmp_path / 'npmrc'}",
                        "go"])
    assert orders[0].files == {"/home/user/.npmrc": b"token=1"}


def test_orders_file_fans_out_with_flags_as_defaults(tmp_path):
    (tmp_path / "issue.md").write_text("issue body")
    (tmp_path / "env").write_text("X=1")
    (tmp_path / "sprint.toml").write_text('''
[[order]]
name = "one"
repo = "tacoda/harbor"
prompt = "first"
env = { B = "2" }

[[order]]
name = "two"
provider = "codex"
prompt_file = "issue.md"
files = { "/home/user/.env" = "env" }
''')
    code, orders, _ = run(["--orders", str(tmp_path / "sprint.toml"), "--provider", "claude",
                           "--model", "m1", "--env", "A=1"])
    assert code == 0
    one, two = sorted(orders, key=lambda o: o.name)
    assert (one.provider, one.model, one.repo, one.env) == ("claude", "m1", "tacoda/harbor",
                                                            {"A": "1", "B": "2"})
    assert (two.provider, two.prompt, two.files) == ("codex", "issue body",
                                                     {"/home/user/.env": b"X=1"})


def test_one_failed_order_does_not_stop_the_rest(tmp_path):
    (tmp_path / "o.toml").write_text(
        '[[order]]\nname = "bad"\nprompt = "a"\n[[order]]\nname = "good"\nprompt = "b"\n')
    code, orders, out = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi"],
                            boat=FakeBoat(fail_on="bad"))
    assert code == 1 and len(orders) == 2
    assert "FAIL  bad: Repo clone failed: auth" in out and "good" in out


@pytest.mark.parametrize("argv, message", [
    (["--provider", "pi"], "needs a prompt"),
    (["x"], "needs a provider"),
    (["--provider", "gpt", "x"], "provider"),
    (["--provider", "pi", "--repo", "not a repo", "x"], "owner/name"),
    (["--env", "NOT_SET_ANYWHERE_123", "x"], "not set"),
    (["--put", "nolocal", "x"], "REMOTE=LOCAL"),
    (["--provider", "pi", "--sandbox", "web", "--snapshot", "s", "x"], "only apply to a new"),
])
def test_bad_input_fails_before_any_sandbox(argv, message):
    code, orders, out = run(argv)
    assert code == 2 and orders == [] and message in out


def test_unknown_keys_in_an_order_file_are_rejected(tmp_path):
    (tmp_path / "o.toml").write_text('[[order]]\nprompt = "a"\nrepository = "x/y"\n')
    code, _, out = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi"])
    assert code == 2 and "repository" in out


def test_orders_route_to_their_workspace(tmp_path):
    tacoda, parento = FakeBoat(), FakeBoat()
    spaces = [FakeWorkspace("tacoda", tacoda), FakeWorkspace("parento", parento)]
    (tmp_path / "o.toml").write_text(
        '[[order]]\nworkspace = "parento"\nprompt = "a"\n'
        '[[order]]\nworkspace = "tacoda"\nprompt = "b"\n')
    code, _, _ = run(["--orders", str(tmp_path / "o.toml"), "--provider", "pi"],
                     workspaces=spaces)
    assert code == 0
    assert [o.prompt for o in parento.orders] == ["a"]
    assert [o.prompt for o in tacoda.orders] == ["b"]


def test_several_workspaces_need_a_choice():
    spaces = [FakeWorkspace("tacoda", FakeBoat()), FakeWorkspace("parento", FakeBoat())]
    code, _, out = run(["--provider", "pi", "x"], workspaces=spaces)
    assert code == 2 and "Choose a workspace" in out
    code, _, _ = run(["--workspace", "parento", "--provider", "pi", "x"], workspaces=spaces)
    assert code == 0
