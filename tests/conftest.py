import pytest


@pytest.fixture(autouse=True)
def private_inbox_state(tmp_path, monkeypatch):
    """No test touches the real inbox state, logs folder, or ~/Downloads."""
    monkeypatch.setattr("harbor.app.DISMISSED_PATH", tmp_path / "inbox.json", raising=False)
    monkeypatch.setattr("harbor.artifacts_pane.DOWNLOADS", tmp_path / "downloads",
                        raising=False)
    monkeypatch.setattr("harbor.app.LOGS", tmp_path / "logs", raising=False)
