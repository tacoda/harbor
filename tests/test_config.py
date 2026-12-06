import pytest

from harbor.config import RepoCommands, Settings, load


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


def test_env_names_are_read_from_the_environment(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    path.write_text('env = ["CS_ACCESS_TOKEN"]\nsetup = "make tools"\n')
    monkeypatch.setenv("CS_ACCESS_TOKEN", "t")
    settings = load(path)
    assert settings.env_values() == {"CS_ACCESS_TOKEN": "t"} and settings.setup == "make tools"
    monkeypatch.delenv("CS_ACCESS_TOKEN")
    with pytest.raises(ValueError, match="CS_ACCESS_TOKEN"):
        settings.env_values()


def test_unknown_keys_are_rejected(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[workspaces.x]\naccount = "y"\n')
    with pytest.raises(ValueError, match="unknown keys workspaces"):
        load(path)


def test_each_repo_has_its_own_commands(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[repo."tacoda/harbor"]\nsetup = "make setup"\nserve = "make serve"\n'
                    'port = 8000\n')
    settings = load(path)
    assert settings.commands_for("tacoda/harbor") == RepoCommands("make setup", "make serve", 8000)
    assert settings.commands_for("tacoda/other") == RepoCommands()


def test_unknown_repo_command_keys_are_rejected(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('[repo."tacoda/harbor"]\nbuild = "make"\n')
    with pytest.raises(ValueError, match="tacoda/harbor.*build"):
        load(path)
