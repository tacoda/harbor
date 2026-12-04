import pytest

from harbor.boat import Boat
from harbor.config import choose, load
from harbor.sprites import Sprites

CONFIG = """
[accounts.tacoda]
backend = "boat"

[accounts.parento]
backend = "sprites"
token_env = "PARENTO_SPRITES"

[accounts.parento.agents]
gemini = "gemini -p {prompt}"

[workspaces.harbor]
account = "tacoda"

[workspaces.app]
account = "parento"
"""


@pytest.fixture
def config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(CONFIG)
    return path


def test_workspaces_connect_to_their_accounts(config, monkeypatch):
    monkeypatch.setenv("BOAT_API_KEY", "b")
    monkeypatch.setenv("PARENTO_SPRITES", "s")
    harbor, app = load(config)
    assert harbor.title == "harbor (tacoda · boat)"
    assert isinstance(harbor.connect(), Boat) and harbor.connect().labels == {
        "harbor/workspace": "harbor"}
    sprites = app.connect()
    assert isinstance(sprites, Sprites) and "gemini" in sprites.providers


def test_a_missing_token_names_the_env_var(config, monkeypatch):
    monkeypatch.delenv("PARENTO_SPRITES", raising=False)
    with pytest.raises(ValueError, match="PARENTO_SPRITES"):
        load(config)[1].connect()


def test_no_config_means_one_unscoped_boat_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("BOAT_API_KEY", "b")
    (only,) = load(tmp_path / "missing.toml")
    assert only.account.backend == "boat" and only.connect().labels is None


def test_choose_needs_a_name_when_there_are_several(config):
    workspaces = load(config)
    assert choose(workspaces, "app").name == "app"
    with pytest.raises(ValueError, match="Choose a workspace"):
        choose(workspaces, None)
    with pytest.raises(ValueError, match="No workspace"):
        choose(workspaces, "nope")


@pytest.mark.parametrize("text, message", [
    ('[accounts.x]\nbackend = "aws"\n', "backend must be"),
    ('[accounts.x]\nbackend = "boat"\n[workspaces.w]\naccount = "y"\n', "account must be"),
    ('[accounts.x]\nbackend = "boat"\n[workspaces.Bad_Name]\naccount = "x"\n', "lowercase"),
    ('[accounts.x]\nbackend = "boat"\n', "at least one"),
])
def test_bad_config_is_rejected(tmp_path, text, message):
    path = tmp_path / "c.toml"
    path.write_text(text)
    with pytest.raises(ValueError, match=message):
        load(path)
