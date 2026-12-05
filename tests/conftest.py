import pytest


@pytest.fixture(autouse=True)
def private_state(tmp_path, monkeypatch):
    """No test touches the real logs folder or ~/Downloads."""
    monkeypatch.setattr("harbor.artifacts_pane.DOWNLOADS", tmp_path / "downloads",
                        raising=False)
    monkeypatch.setattr("harbor.app.LOGS", tmp_path / "logs", raising=False)
