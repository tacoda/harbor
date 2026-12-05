import pytest

from harbor.config import RepoCommands, Settings, init, load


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


def test_the_api_key_can_come_from_the_config(tmp_path, monkeypatch):
    monkeypatch.delenv("BOAT_API_KEY", raising=False)
    path = tmp_path / "config.toml"
    path.write_text('api_key = "from-file"\n')
    assert load(path).connect() is not None


def test_the_env_var_wins_over_the_config(monkeypatch):
    monkeypatch.setenv("BOAT_API_KEY", "from-env")
    assert Settings(api_key="from-file").token == "from-env"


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


def test_init_writes_a_private_config_with_the_key(tmp_path):
    path = tmp_path / "harbor" / "config.toml"
    init(path, 'k"1')
    assert load(path).api_key == 'k"1'
    assert path.stat().st_mode & 0o777 == 0o600


def test_init_never_overwrites_a_config(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text('repo_owners = ["tacoda"]\n')
    with pytest.raises(FileExistsError):
        init(path, "k")
    assert load(path).repo_owners == ("tacoda",)
