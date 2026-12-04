import subprocess
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from harbor.core import NotSupported, Order
from harbor.sprites import Sprites, agent_script


def info(name, labels, status="warm"):
    return SimpleNamespace(name=name, labels=labels, status=status, primary_region="ord",
                           url=None, created_at=None)


def client_with(*sprites):
    client = MagicMock()
    client.list_sprites.return_value = SimpleNamespace(sprites=list(sprites), has_more=False)
    return client


def test_workspace_sees_only_its_labeled_sprites():
    client = client_with(info("api", ["harbor-ws-app"]), info("other", []))
    assert [b.name for b in Sprites(client, workspace="app").boxes()] == ["api"]
    assert [b.name for b in Sprites(client).boxes()] == ["api", "other"]


def test_check_knows_only_configured_providers_and_has_no_snapshots():
    sprites = Sprites(MagicMock(), agents={"gemini": "gemini -p {prompt}"})
    assert sprites.providers == ["claude", "codex", "gemini"]
    sprites.check(Order(prompt="x", provider="gemini"))
    with pytest.raises(ValueError, match="No command"):
        sprites.check(Order(prompt="x", provider="pi"))
    with pytest.raises(ValueError, match="snapshot"):
        sprites.check(Order(prompt="x", provider="claude", snapshot="s"))


def test_unsupported_operations_say_what_to_do():
    with pytest.raises(NotSupported, match="sleep"):
        Sprites(MagicMock()).stop("api")


def test_agent_script_is_valid_bash_and_keeps_the_prompt_out_of_the_shell():
    order = Order(prompt="$(rm -rf ~); echo 'hi'", provider="codex", repo="tacoda/harbor")
    script = agent_script("harbor-ab12cd34", order, Sprites(MagicMock()).command("codex"))
    subprocess.run(["bash", "-n", "-c", script], check=True)
    assert "rm -rf" not in script
    assert '"$HARBOR_PROMPT"' in script and "cd ~/harbor" in script
    assert "sprite-env services stop harbor-ab12cd34" in script


def test_dispatch_creates_labeled_sprite_clones_and_starts_a_service():
    client = MagicMock()
    sprite = client.sprite.return_value
    sprite.run.return_value = SimpleNamespace(returncode=0, stderr=b"")
    sprite.get_service.return_value.state = SimpleNamespace(status="running")
    order = Order(prompt="go", provider="claude", model="opus", repo="tacoda/harbor",
                  name="api", env={"A": "1"})

    box, agent = Sprites(client, workspace="app").dispatch(order)

    assert box == "api" and agent.startswith("harbor-")
    client.create_sprite.assert_called_once_with("api", labels=["harbor-ws-app"],
                                                 wait_for_capacity=True)
    assert "gh repo clone tacoda/harbor" in sprite.run.call_args.args[2]
    env = sprite.create_service.call_args.kwargs["env"]
    assert (env["A"], env["HARBOR_MODEL"], env["HARBOR_PROVIDER"]) == ("1", "opus", "claude")
    sprite.start_service.assert_not_called()  # create already started it


def test_dispatch_into_existing_sprite_does_not_create_one():
    client = MagicMock()
    client.sprite.return_value.get_service.return_value.state = None
    Sprites(client).dispatch(Order(prompt="go", provider="codex", sandbox="api"))
    client.get_sprite.assert_called_once_with("api")
    client.create_sprite.assert_not_called()
    client.sprite.return_value.start_service.assert_called_once()


def test_failed_clone_starts_no_agent():
    client = MagicMock()
    client.sprite.return_value.run.return_value = SimpleNamespace(returncode=128, stderr=b"auth")
    with pytest.raises(RuntimeError, match="auth"):
        Sprites(client).dispatch(Order(prompt="go", provider="codex", repo="a/b", sandbox="api"))
    client.sprite.return_value.create_service.assert_not_called()
