# Harbor

<!-- voice-register: informational -->

Harbor runs one workflow fast: do this task, on this repo, in this sandbox,
with this provider and this model. It works with [Boat](https://boat.dev)
sandboxes and fly.io [Sprites](https://sprites.dev). You find any workspace,
sandbox, agent, or shell by search, then act on it with single-key shortcuts. A command line with flags
or an order file does the same work without the TUI.

It doesn't manage local terminal panes (herdr already does that), and it doesn't
edit Boat environments, secrets, or webhooks.

## Install

```bash
uv tool install git+ssh://git@github.com/tacoda/harbor.git
cp config.example.toml ~/.config/harbor/config.toml   # then edit it
export BOAT_API_KEY=...    # https://boat.dev/dashboard?tab=api-keys
export SPRITE_TOKEN=...    # https://sprites.dev/account
harbor
```

To run from a clone instead, use `uv run harbor`. Without a config file,
Harbor shows one Boat workspace that uses `BOAT_API_KEY` and lists every
sandbox.

## Accounts and workspaces

An account is a backend plus the name of the env var that holds its token.
The config file never holds a secret. A workspace picks an account:

```toml
[accounts.tacoda]
backend = "boat"            # token from BOAT_API_KEY

[accounts.parento]
backend = "sprites"         # token from SPRITE_TOKEN

[workspaces.tacoda]
account = "tacoda"
git = "~/.gitconfig-tacoda"   # a gitconfig profile file
repo_owners = ["tacoda"]      # where the repo list comes from

[workspaces.parento]
account = "parento"
git = "~/.gitconfig-parento"
```

A workspace's `git` profile does two things. Its `user.name` and `user.email`
go onto every box before the agent starts, so commits carry the right identity.
Its `core.sshCommand` key (`ssh -i ~/.ssh/id_tacoda`) is the key Harbor uses to
SSH into the box. Set `ssh_key` to use a different key. Your private key never
leaves your machine, and pushing from the box still uses the backend's GitHub
access.

The repo list comes from `gh repo list` for each of `repo_owners`, or for your
own account when the list is empty. Set `gh_user` to list as a gh account other
than the active one.

A workspace owns the boxes that carry its label (`harbor/workspace` on Boat,
`harbor-ws-NAME` on Sprites). So two workspaces on one account still show
different boxes. A box you made outside Harbor shows up only after you add the
label. If an account's token isn't set, its workspace shows that in red and the
rest keep working.

## The TUI

| Key | Action |
|---|---|
| `ctrl+p` or `/` | Find a workspace, sandbox, agent, or shell |
| `escape` | Step back: agent to sandbox, sandbox to workspace |
| `a` | Task on the selected sandbox: repo, provider, model, prompt |
| `d` | Same form in the selected workspace: a new sandbox, or pick a running one |
| `n` | New empty sandbox in the selected workspace |
| `s` / `r` / `f` | Stop, resume, or fork the selected sandbox |
| `e` | Rename the sandbox |
| `x` | Delete the sandbox for good. Type its id to confirm. |
| `p` / `t` / `i` | Prompt, steer, or interrupt the selected agent |
| `c` | Open a shell on the sandbox, inside Harbor (Boat) |
| `ctrl+]` | Leave a shell. It keeps running, and `c` brings it back. |
| `o` | Open the sandbox's desktop (Boat) or URL (Sprites) |
| `g` / `q` | Refresh or quit |

Search matches as you type: `sandbox web`, `agent codex`, `shell web`, or
`workspace tacoda`. Picking a sandbox, agent, or workspace makes it the current
one, and every key acts on it. Picking a shell opens SSH straight away. Search
reads the last refresh, so it doesn't wait on the network.

A workspace shows its dashboard: four numbers (sandboxes up, agents running,
agents waiting on you, and cost this month), then two lists. **Sandboxes** has
every sandbox with its agents under it. **Needs attention** has, most urgent
first:

- sandboxes in error, with degraded health, or with a failed setup
- sandboxes that stop by themselves within 15 minutes while an agent works
- agents that finished and are waiting for you to prompt them
- sandboxes that are up with nothing running, which still cost money

The highlighted row is what every key acts on, so you can stop, resume, fork,
dispatch to, or open a shell on a sandbox without leaving the dashboard. The
line under the numbers says which row that is. Press Enter on a row to open it. A sandbox shows its details and its agents,
an agent shows its prompts and output, and `escape` steps back out.
Everything refreshes every 5 seconds.

In the form, the repo field is the workspace's gh repo list, labeled
`name · owner`. Open it and type `har` to jump to `harbor`. If gh isn't
available, the field takes `owner/name` as text instead.

The form has no default provider, so you pick one each session. After that it
remembers your provider and model. Leave the model blank to use the harness
default.

## The command line

```bash
harbor dispatch --workspace tacoda --sandbox web --repo tacoda/harbor --provider codex --model gpt-5 "fix the flaky test"
gh issue view 42 | harbor dispatch --workspace parento --repo tacoda/harbor --provider claude -
harbor dispatch --workspace tacoda --orders sprint.toml --provider claude
```

`--workspace` is required when you have more than one. `--sandbox` takes an id
or an exact name. Leave it out to create a new sandbox. Only a new sandbox
takes `--name`, `--snapshot`, `--env`, and `--put REMOTE=LOCAL`. `--env KEY`
without a value copies `KEY` from your shell, which keeps secrets out of your
shell history.

To run many tasks at once, list them in a TOML file. Each order can name its
own workspace:

```toml
[[order]]
workspace = "tacoda"
sandbox = "web"
repo = "tacoda/harbor"
provider = "codex"
model = "gpt-5"
prompt = "Fix the flaky test in tests/test_app.py"

[[order]]
workspace = "parento"
repo = "tacoda/keystone"
provider = "claude"
prompt_file = "issues/42.md"          # relative to this file
env = { LOG_LEVEL = "debug" }
files = { "/tmp/notes.md" = "notes.md" }   # absolute box path = local path
```

Flags act as defaults, and each `[[order]]` overrides them. Harbor runs up to
8 orders at once and prints one line per order. It exits with 1 if any order
failed, and with 2 if the input was bad. Harbor checks every order before it
starts anything: an unknown key, a missing provider, a provider the workspace
doesn't know, or a bad repo stops the run before any sandbox exists.

## Boat and Sprites differ

| | Boat | Sprites |
|---|---|---|
| Agent | A Boat conversation | A sprite service that runs the agent CLI once |
| Providers | Boat's harness list | `claude`, `codex`, plus any in `[accounts.X.agents]` |
| Prompt, steer | Yes | No: start another agent with `a` |
| Stop, resume, fork, rename | Yes | No: sprites sleep and wake on their own |
| Snapshot | Saved snapshots | Not supported |
| Output | Boat events | The service log, last 200 lines |

On Sprites, each agent service holds a Sprites task with a heartbeat, so the
sprite stays awake while the agent works. When the CLI exits, the service
releases the task and stops itself. A marker file keeps a restarted service
from running the same task twice. The CLIs run with their permission prompts
off (`--dangerously-skip-permissions`, `--dangerously-bypass-approvals-and-sandbox`),
because the sprite is the sandbox. The agent CLI must be signed in on the
sprite, or you pass its API key with `env`.

## SSH

`c` authorizes the workspace's public key (`KEY.pub`) on the sandbox, then runs
`ssh` in a terminal inside Harbor. `ctrl+]` takes you back to the dashboard and
leaves the shell running; the sandbox's row shows `⌨ shell open`, and `c` on it
returns to the same session. Exiting the shell closes it. Boat reports the
sandbox's host key, and Harbor writes it to `~/.config/harbor/known_hosts`,
so `ssh` checks the host on the first connection too
(`StrictHostKeyChecking=yes`). A stopped sandbox needs `r` first. Sprites
don't support `c`. Use `sprite console` from the sprite CLI instead.

## How the repo gets there

Harbor runs the git identity commands, then
`[ -d ~/name ] || gh repo clone owner/name ~/name || git clone ...`, on the box
(on a new Boat sandbox, as its setup script). A second task on the same repo
reuses the folder. Harbor waits for the clone before it starts the agent. If
the clone fails, you get the error and no agent starts. A private repo needs
GitHub access on the box.

## Develop

```bash
uv run pytest
uv run ruff check .
```

Tests drive the real UI with Textual's pilot against fake backends. Nothing in
the suite touches the network.

## License

MIT. See [LICENSE](LICENSE).
