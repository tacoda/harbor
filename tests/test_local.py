import subprocess
from types import SimpleNamespace

import pytest

from harbor import local
from harbor.core import SshTarget


def test_git_profile_gives_identity_and_ssh_key(tmp_path):
    profile = tmp_path / "gitconfig"
    profile.write_text("[user]\n\tname = Ian Johnson\n\temail = tacoda@hey.com\n"
                       "[core]\n\tsshCommand = ssh -i ~/.ssh/id_tacoda\n")
    identity = local.git_identity(str(profile))
    assert (identity.name, identity.email) == ("Ian Johnson", "tacoda@hey.com")
    assert identity.command() == ("git config --global user.name 'Ian Johnson' && "
                                  "git config --global user.email tacoda@hey.com")
    assert local.profile_key(str(profile)) == "~/.ssh/id_tacoda"
    assert local.profile_key(None) is None


def test_list_repos_asks_gh_per_owner_as_the_chosen_user(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs.get("env", {}).get("GH_TOKEN")))
        out = "tok\n" if command[1] == "auth" else f"{command[3]}/b\n{command[3]}/a\n"
        return SimpleNamespace(stdout=out)
    monkeypatch.setattr(local.subprocess, "run", fake_run)

    assert local.list_repos(("tacoda", "parento"), "tacoda") == [
        "parento/a", "parento/b", "tacoda/a", "tacoda/b"]
    assert calls[0][0][:4] == ["gh", "auth", "token", "--user"]
    assert {token for _, token in calls[1:]} == {"tok"}


def test_host_key_is_pinned_per_host_and_port(tmp_path):
    known = tmp_path / "known_hosts"
    target = SshTarget("1.2.3.4", 2222, "user", "ssh-ed25519 AAAAOLD")
    assert local.pin(target, known)
    assert local.pin(SshTarget("1.2.3.4", 2222, "user", "ssh-ed25519 AAAANEW"), known)
    assert known.read_text() == "[1.2.3.4]:2222 ssh-ed25519 AAAANEW\n"
    assert not local.pin(SshTarget("h", 22, "user", None), known)


def test_ssh_command_checks_the_pinned_host_key(tmp_path):
    argv = local.ssh_command(SshTarget("1.2.3.4", 22, "user", "k"), "/k/id", pinned=True,
                             known_hosts=tmp_path / "kh")
    assert argv[:5] == ["ssh", "-i", "/k/id", "-p", "22"]
    assert "StrictHostKeyChecking=yes" in argv and argv[-1] == "user@1.2.3.4"


def test_gh_uses_a_separate_config_dir_and_explains_a_missing_token(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(stdout="tok\n")

    monkeypatch.setattr(local.subprocess, "run", fake_run)
    env = local.gh_env("tacoda", "~/.config/gh-tacoda")
    assert env["GH_CONFIG_DIR"].endswith("/.config/gh-tacoda")
    assert env["GH_TOKEN"] == "tok"
    assert "GITHUB_TOKEN" not in env
    assert calls[0][1]["env"]["GH_CONFIG_DIR"] == env["GH_CONFIG_DIR"]

    def failing(command, **kwargs):
        raise subprocess.CalledProcessError(1, command, stderr="no token")

    monkeypatch.setattr(local.subprocess, "run", failing)
    with pytest.raises(ValueError, match="GH_CONFIG_DIR=.*gh auth login"):
        local.gh_env("tacoda", "~/.config/gh-tacoda")
