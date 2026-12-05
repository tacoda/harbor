import pytest


@pytest.fixture(autouse=True)
def private_inbox_state(tmp_path, monkeypatch):
    """No test reads or writes the real ~/.local/state/harbor/inbox.json."""
    monkeypatch.setattr("harbor.app.DISMISSED_PATH", tmp_path / "inbox.json", raising=False)
