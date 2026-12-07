"""Building the base image: script, wait, credential check, snapshot, cleanup."""

import pytest

from harbor.base import BaseBuild
from harbor.config import Settings
from harbor.core import Snapshot


class FakeBoat:
    """The base-build seam: records what the build did, in order."""

    def __init__(self, setup="done", setup_error="", credentials=()):
        self.calls = []
        self.setup, self.setup_error, self.credentials = setup, setup_error, list(credentials)

    def build_box(self, script, auto_stop_seconds):
        self.calls.append(("build_box", script))
        return "bx_build"

    def setup_state(self, sandbox_id):
        return self.setup, self.setup_error

    def credential_files(self, sandbox_id):
        return self.credentials

    def save_snapshot(self, sandbox_id, name):
        self.calls.append(("save_snapshot", sandbox_id, name))

    def wait_snapshot(self, name):
        return Snapshot(name, "ready")

    def delete(self, sandbox_id):
        self.calls.append(("delete", sandbox_id))


def build(tmp_path, boat, **settings):
    path = tmp_path / "base.sh"
    path.write_text("make tools\n")
    return BaseBuild(boat, Settings(base=str(path), snapshot="base", **settings))


def test_run_builds_then_replaces_the_snapshot_and_deletes_the_sandbox(tmp_path):
    boat = FakeBoat()
    said = []
    snapshot = build(tmp_path, boat).run(said.append)
    assert snapshot.name == "base" and snapshot.status == "ready"
    assert boat.calls == [("build_box", "make tools\n"), ("save_snapshot", "bx_build", "base"),
                          ("delete", "bx_build")]
    assert "base is ready" in said[-1]


def test_run_without_a_script_or_a_missing_file_is_a_valueerror(tmp_path):
    with pytest.raises(ValueError, match="base = "):
        BaseBuild(FakeBoat(), Settings()).script()
    build = BaseBuild(FakeBoat(), Settings(base=str(tmp_path / "nope.sh")))
    with pytest.raises(ValueError, match="nope.sh"):
        build.script()


def test_a_failed_setup_stops_the_build_and_keeps_the_sandbox(tmp_path):
    boat = FakeBoat(setup="failed", setup_error="npm could not install")
    with pytest.raises(RuntimeError, match="npm could not install"):
        build(tmp_path, boat).run()
    assert ("save_snapshot",) not in [c[:1] for c in boat.calls]
    assert ("delete",) not in [c[:1] for c in boat.calls]


def test_credential_files_on_the_disk_stop_the_save(tmp_path):
    boat = FakeBoat(credentials=[".npmrc", ".aws/credentials"])
    with pytest.raises(RuntimeError, match=r"\.npmrc"):
        build(tmp_path, boat).run()
    assert [c[0] for c in boat.calls] == ["build_box"]


def test_the_image_is_always_saved_as_base_even_when_agents_point_elsewhere(tmp_path):
    boat = FakeBoat()
    path = tmp_path / "base.sh"
    path.write_text("make tools\n")
    BaseBuild(boat, Settings(base=str(path), snapshot="tools")).run()
    assert boat.calls[1] == ("save_snapshot", "bx_build", "base")
