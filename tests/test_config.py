import pytest

from harbor.config import Settings, load


def test_no_file_means_defaults(tmp_path):
    assert load(tmp_path / "missing.toml") == Settings()


def test_settings_read_the_git_profile(tmp_path, monkeypatch):
    profile = tmp_path / "gitconfig"
    profile.write_text("[user]\n\tname = Ian\n\temail = tacoda@hey.com\n"
                       "[core]\n\tsshCommand = ssh -i ~/.ssh/id_tacoda\n")
    path = tmp_path / "config.toml"
    path.write_text(f'git = "{profile}"\nrepo_owners = ["tacoda"]\n')
    settings = load(path)
    assert settings.repo_owners == ("tacoda",)
    assert settings.key == "~/.ssh/id_tacoda"
    monkeypatch.setenv("BOAT_API_KEY", "k")
    assert settings.connect().identity.email == "tacoda@hey.com"


def test_a_missing_token_names_the_env_var(monkeypatch):
    monkeypatch.delenv("MY_BOAT", raising=False)
    with pytest.raises(ValueError, match="MY_BOAT"):
        Settings(token_env="MY_BOAT").connect()


def test_unknown_keys_are_rejected(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[workspaces.x]\naccount = "y"\n')
    with pytest.raises(ValueError, match="unknown keys workspaces"):
        load(path)
