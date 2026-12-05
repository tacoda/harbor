# Harbor

<!-- voice-register: informational -->

Harbor is a terminal UI for [Boat](https://boat.dev) sandboxes and the coding
agents that run in them. Home is a global view of what's going on. A sandbox's
view holds its agents and a shell, and an agent's view holds its results and
artifacts, with a bar for messaging it. Single keys do the work, and `escape`
steps back.

It doesn't manage local terminal panes (herdr already does that), and it doesn't
edit Boat environments, secrets, or webhooks.

## Install

```bash
uv tool install git+ssh://git@github.com/tacoda/harbor.git
cp config.example.toml ~/.config/harbor/config.toml   # then edit it
export BOAT_API_KEY=...    # https://boat.dev/dashboard?tab=api-keys
harbor
```

To run from a clone instead, use `uv run harbor`.

## Config

Every key is optional, and the file never holds a secret:

```toml
token_env = "BOAT_API_KEY"      # the env var that holds your Boat API key
git = "~/.gitconfig-tacoda"     # a gitconfig profile file
repo_owners = ["tacoda"]        # where the repo list comes from
# gh_user = "tacoda"            # gh account to list repos as
# ssh_key = "~/.ssh/id_tacoda"  # override the profile's key
# base_url = "https://boat.dev/api/v1"
```

The `git` profile does two things. Its `user.name` and `user.email` go onto a
sandbox before an agent starts, so commits carry the right identity. Its
`core.sshCommand` key (`ssh -i ~/.ssh/id_tacoda`) is the key Harbor uses for
shells. Your private key never leaves your machine, and pushing from a sandbox
still uses Boat's GitHub access.

The repo list comes from `gh repo list` for each of `repo_owners`, or for your
own gh account when the list is empty.

## Home

Home shows four numbers (sandboxes up, agents running, agents waiting on you,
and cost this month), then one line per sandbox with what needs a look, most
urgent first:

| Badge | Meaning |
|---|---|
| `▲ …` | An error, degraded health, or a failed setup |
| `◷ stops soon` | It stops by itself within 15 minutes while an agent works |
| `● 2 running` | Agents at work |
| `? 1 asks` | Agents whose last reply ends in a question |
| `○ 1 waiting` | Agents that finished and wait for you |
| `$ idle, still billing` | Up with nothing running |

Home only shows. `Enter` opens a sandbox, `n` creates one, `/` (or `ctrl+p`)
searches sandboxes, agents, and shells, `g` refreshes, and `q` quits.

`C` copies what you're looking at, on any screen: the highlighted sandbox's id
on Home, the sandbox's id in its view, the highlighted reply in Results, the
artifact in the viewer, or an open reply. It uses your terminal's clipboard
support (OSC 52), and `pbcopy` too on macOS, so it works in any terminal.
Everything refreshes every 5 seconds.

## A sandbox's view

Its details sit on top, with two tabs: **Agents** (`1`) and **Shell** (`2`).
Keys act on the sandbox, and the footer shows only the ones that fit its state:

| Key | Action | Shown |
|---|---|---|
| `r` | Start it | when it's stopped |
| `s` | Stop it | when it's running |
| `a` | New agent: repo, provider, model, prompt | always |
| `c` | Open its shell | when it's running |
| `o` | Open its desktop in your browser | when it's running |
| `f` / `e` | Fork or rename it | always |
| `x` | Delete it for good (type its id to confirm) | always |
| `h` | Show hidden agents | always |
| `Enter` | Open the highlighted agent's view | |
| `escape` | Back to Home | |

The agent form has no default provider, so you pick one the first time; after
that it remembers your provider and model. The repo field is your gh repo
list: open it and type `har` to jump to `harbor`.

**The shell** is a real terminal inside Harbor. Harbor authorizes your public
key on the sandbox, writes the host key Boat reports to
`~/.config/harbor/known_hosts`, and runs `ssh` with
`StrictHostKeyChecking=yes`. Every key goes to the shell except `ctrl+]`, which
takes you back to the Agents tab. The shell keeps running while you're
elsewhere, so `c` brings it back. Exiting the shell closes it.

## An agent's view

Two tabs, **Results** (`1`) and **Artifacts** (`2`), and the message bar at
the bottom. Keys act on the agent, and the footer shows only the ones that fit
what it's doing:

| Key | Action | Shown |
|---|---|---|
| `y` / `d` | Approve or deny. Deny asks for an optional reason. | when its turn is over |
| `r` | Continue it | when its turn is over |
| `t` | Steer it | while it works |
| `s` | Stop it. The sandbox stays up. | while it works |
| `p` | Send it feedback | always |
| `x` | Hide it from Harbor (Boat keeps it), or bring a hidden one back | always |
| `v` | Show the Artifacts tab | always |
| `escape` | Back to the sandbox (from the message bar: back to the results) | |

Agents always run in the background. Boat has no approval gate, so approving
and denying are replies: `y` sends "Approved. Go ahead.", `d` sends "Denied.
Don't do that." plus your reason, and `p` sends whatever you type.

**The message bar** sends a message when you press `Enter`, or steers the agent
if it's mid-turn. `F8` interrupts it.

**Results** lists every reply the agent wrote, newest first, with the time.
`Enter` opens one whole.

**Artifacts** lists what the agents made on the sandbox, with a viewer beside
the list:

| Artifact | What you see |
|---|---|
| diff | One per changed repo under `~`: commits not upstream yet, `git status`, and the full diff against the upstream branch |
| file | Each changed or new file in those repos, with syntax colors |
| image | Images from the last day under `~` and `/tmp`. `Enter` downloads one and opens it on this machine. |
| conversation | The agent's full conversation |
| commands | The commands Boat ran on the sandbox, without Harbor's own |

It only reads; it never touches a repo's index. `F5` lists again.

## The command line

`harbor agent` starts agents on boats without the TUI. Every order needs a
boat (a sandbox id or name) and a provider:

```bash
harbor agent --boat web --repo tacoda/harbor --provider codex --model gpt-5 "fix the flaky test"
gh issue view 42 | harbor agent --boat web --repo tacoda/harbor --provider claude -
harbor agent --orders sprint.toml --provider claude
```

An order file lists many tasks as `[[order]]` tables with the same keys as the
flags (`prompt` or `prompt_file`, `boat`, `repo`, `provider`, `model`). Flags
act as defaults. Harbor checks every order before it starts anything, starts a
stopped boat first, runs up to 8 orders at once, prints one line per order, and
exits with 1 if any failed.

## How the repo gets there

Before an agent starts, Harbor puts your prompt first and a note about the
clone after it, so previews show your words. Then it runs the git identity
commands and
`[ -d ~/name ] || gh repo clone owner/name ~/name || git clone ...` on the
sandbox. A second task on the same repo reuses the folder. If the clone fails,
you get the error and no agent starts.

## Develop

```bash
uv run pytest
uv run ruff check .
```

Tests drive the real UI with Textual's pilot against a fake Boat, and the shell
tests run a local `bash` in a real pseudo-terminal. Nothing touches the network.

## License

MIT. See [LICENSE](LICENSE).
