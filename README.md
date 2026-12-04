# Harbor

<!-- voice-register: informational -->

Harbor runs one workflow fast: do this task, on this repo, in this sandbox,
with this provider and this model. It drives [Boat](https://boat.dev)
sandboxes from a terminal UI with single-key shortcuts, or from the command
line with flags or an order file. Harbor resumes a stopped sandbox (or creates
a new one), clones the repo, and starts the agent.

It doesn't manage local terminal panes (herdr already does that), and it doesn't
edit Boat environments, secrets, or webhooks.

## Install

```bash
uv tool install git+ssh://git@github.com/tacoda/harbor.git
export BOAT_API_KEY=...   # https://boat.dev/dashboard?tab=api-keys
harbor
```

To run from a clone instead, use `uv run harbor`. Set `BOAT_BASE_URL` only if
you use a Boat host other than `https://boat.dev/api/v1`.

## The TUI

| Key | Action |
|---|---|
| `a` | Task on the selected sandbox: repo, provider, model, prompt |
| `d` | Same form, on a new sandbox |
| `n` | New empty sandbox |
| `s` / `r` / `f` | Stop, resume, or fork the selected sandbox |
| `e` | Rename the sandbox |
| `x` | Delete the sandbox for good. Type its id to confirm. |
| `p` / `t` / `i` | Prompt, steer, or interrupt the selected agent |
| `o` | Open the sandbox desktop in your browser |
| `g` / `q` | Refresh or quit |

The left side lists sandboxes, with each sandbox's agents under it. An agent is
a Boat conversation. Select one and its prompts and replies show on the right.
The list refreshes every 5 seconds.

The form has no default provider, so you pick one each session. After that it
remembers your provider and model, and the next task is a repo, a prompt, and
Enter. Leave the model blank to use the harness default from your Boat Agents
dashboard.

## The command line

```bash
harbor dispatch --sandbox web --repo tacoda/harbor --provider codex --model gpt-5 "fix the flaky test"
gh issue view 42 | harbor dispatch --sandbox web --repo tacoda/harbor --provider claude -
harbor dispatch --provider claude --prompt-file task.md --snapshot node-base --env GH_TOKEN
```

`--sandbox` takes an id (`bx_...`) or an exact name. Leave it out to create a
new sandbox. Only a new sandbox takes `--name`, `--snapshot`, `--env`, and
`--put REMOTE=LOCAL`, because an existing one already has its env and disk.
`--env KEY` without a value copies `KEY` from your shell, which keeps secrets
out of your shell history.

To run many tasks at once, list them in a TOML file:

```toml
[[order]]
sandbox = "web"
repo = "tacoda/harbor"
provider = "codex"
model = "gpt-5"
prompt = "Fix the flaky test in tests/test_app.py"

[[order]]
repo = "tacoda/keystone"
provider = "claude"
prompt_file = "issues/42.md"          # relative to this file
snapshot = "python-base"
env = { LOG_LEVEL = "debug" }
files = { "/home/user/.npmrc" = "npmrc" }
```

```bash
harbor dispatch --orders sprint.toml --model gpt-5
```

Flags act as defaults, and each `[[order]]` overrides them. Harbor runs up to
8 orders at once and prints one line per order. It exits with 1 if any order
failed, and with 2 if the input was bad. Harbor checks the whole file before it
starts anything: an unknown key, a missing provider, or a bad repo stops the
run before any sandbox exists.

## How the repo gets there

On a new sandbox, Harbor passes a setup script. On an existing one, it runs
the same command:
`[ -d ~/name ] || gh repo clone owner/name ~/name || git clone ...`.
So a second task on the same repo reuses the folder. Harbor waits for the
clone before it sends the prompt. If the clone fails, you get Boat's error and
no agent starts. A private repo needs GitHub access in your Boat environment.

## Develop

```bash
uv run pytest
uv run ruff check .
```

Tests drive the real UI with Textual's pilot against a fake Boat. Nothing in
the suite touches the network.

## License

MIT. See [LICENSE](LICENSE).
