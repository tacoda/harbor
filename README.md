# Harbor

<!-- voice-register: informational -->

Harbor is a terminal UI for [Boat](https://boat.dev) sandboxes and the agents
running in them. You get one screen and single-key shortcuts with no prefix
chord. Press `d`, type a repo and a prompt, pick a provider and model, and
Harbor creates the sandbox, clones the repo, and starts the agent.

It doesn't manage local terminal panes (herdr already does that), and it doesn't
edit Boat environments, secrets, snapshots, or webhooks.

## Install

```bash
uv tool install git+ssh://git@github.com/tacoda/harbor.git
export BOAT_API_KEY=...   # https://boat.dev/dashboard?tab=api-keys
harbor
```

To run from a clone instead, use `uv run harbor`.

| Variable | Default | Use |
|---|---|---|
| `BOAT_API_KEY` | none, required | Boat API key |
| `BOAT_BASE_URL` | `https://boat.dev/api/v1` | API host |
| `HARBOR_PROVIDER` | `claude` | First provider in the dispatch form |

## Keys

| Key | Action |
|---|---|
| `d` | Dispatch: new sandbox, optional repo, provider, model, prompt |
| `n` | New empty sandbox |
| `s` / `r` / `f` | Stop, resume, or fork the selected sandbox |
| `e` | Rename the sandbox |
| `x` | Delete the sandbox for good. Type its id to confirm. |
| `a` | New agent on the selected sandbox |
| `p` / `t` / `i` | Prompt, steer, or interrupt the selected agent |
| `o` | Open the sandbox desktop in your browser |
| `g` / `q` | Refresh or quit |

The left side lists sandboxes, with each sandbox's agents under it. An agent is
a Boat conversation. Select one and its prompts and replies show on the right.
The list refreshes every 5 seconds.

The dispatch form remembers the last provider and model, so a second dispatch
is a repo, a prompt, and Enter. Leave the model blank to use the harness
default from your Boat Agents dashboard.

## How the repo gets there

Harbor passes a setup script to the new sandbox:
`gh repo clone owner/name ~/name`, falling back to `git clone`. Then it waits
for the script to finish before it sends the prompt. If the clone fails, you
get Boat's error and no agent starts. A private repo needs GitHub access in
your Boat environment.

## Develop

```bash
uv run pytest
uv run ruff check .
```

Tests drive the real UI with Textual's pilot against a fake Boat. Nothing in
the suite touches the network.

## License

MIT. See [LICENSE](LICENSE).
