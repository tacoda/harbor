# Harbor

<!-- voice-register: informational -->

Harbor is a terminal UI for [Boat](https://boat.dev) sandboxes and the coding
agents that run in them. It opens on a dashboard of every sandbox and what
needs you. From there, single keys act on the highlighted row, and panes give
you a live shell or a streaming agent conversation without leaving Harbor.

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

## The dashboard

Harbor opens on four numbers (sandboxes up, agents running, agents waiting on
you, and cost this month), then two lists. **Sandboxes** fills the width, with
every sandbox and its agents under it, one line each. **Needs attention** sits
below it, most urgent first:

- sandboxes in error, with degraded health, or with a failed setup
- sandboxes that stop by themselves within 15 minutes while an agent works
- agents that finished and are waiting for you, with what they said last:
  `? asks:` when the reply ends in a question, `○ finished:` otherwise
- sandboxes that are up with nothing running, which still cost money

Agents always run in the background. Boat has no approval gate, so approving
and denying are replies: `y` sends "Approved. Go ahead.", `d` sends "Denied.
Don't do that." plus your reason, and `p` sends whatever you type.

The highlighted row is what every key acts on, and the line under the numbers
says which row that is. The dashboard refreshes every 5 seconds.

## Keys

| Key | Action |
|---|---|
| `/` or `ctrl+p` | Search sandboxes, agents, and shells |
| `n` | Create a sandbox, empty or from a snapshot |
| `S` | Snapshots: save the highlighted sandbox, or delete a snapshot |
| `a` | Start an agent on the sandbox: repo, provider, model, prompt |
| `Enter` | On an agent: type a message to it. On a sandbox: open a shell pane. |
| `c` | Open a shell pane on the sandbox |
| `v` | Open the artifacts pane: diffs, changed files, images, and logs |
| `r` / `s` | Start or stop. On an agent row, `r` continues a stopped agent and `s` stops it; the sandbox stays as it is. |
| `f` | Fork the sandbox |
| `e` | Rename the sandbox |
| `x` | Delete the sandbox for good (type its id to confirm). On an agent row, `x` removes the agent from Harbor; it still exists on Boat. |
| `h` | Show hidden agents, marked `⊘ hidden`. `x` on one brings it back. |
| `y` / `d` | Approve or deny a waiting agent. Deny asks for an optional reason. |
| `p` / `t` / `i` | Give feedback, steer a working agent, or interrupt it |
| `o` | Open the sandbox's desktop in your browser |
| `w` | Show the panes |
| `F2` | Next pane |
| `escape` | Back to the dashboard. Panes keep running. |
| `g` / `q` | Refresh or quit |

The agent form has no default provider, so you pick one the first time. After
that it remembers your provider and model. Leave the model blank to use the
harness default. The repo field is your gh repo list: open it and type `har` to
jump to `harbor`.

## Talking to an agent

Highlight an agent row and its conversation streams in under the lists, as the
model writes it. Tool calls show as `⚙ Read · /home/user/caml`, and a failed
prompt shows why. `Enter` on the row puts you in the message box under it:
`Enter` there sends a message, or steers the agent if it's mid-turn. `F8`
interrupts it, and `escape` goes back to the list. Moving off the row only
stops Harbor from following; the agent keeps working on Boat.

## Panes

Panes tile: one fills the screen, and more sit two to a row. Each pane keeps
running when you go back to the dashboard, and its row shows `▣ pane open`.

Panes hold shells and artifacts. **A shell pane** is a real terminal inside Harbor. Harbor authorizes your
public key on the sandbox, writes the host key Boat reports to
`~/.config/harbor/known_hosts`, and runs `ssh` with
`StrictHostKeyChecking=yes`. Every key goes to the shell except `F2`, and
`ctrl+]`, which takes you back to the dashboard. Exiting the shell closes the
pane. A stopped sandbox needs `r` first.

**The artifacts pane** lists what the agents made on a sandbox, with a viewer
beside the list:

| Artifact | What you see |
|---|---|
| diff | One per changed repo under `~`: commits not upstream yet, `git status`, and the full diff against the upstream branch |
| file | Each changed or new file in those repos, with syntax colors |
| image | Images from the last day under `~` and `/tmp`. `Enter` downloads one and opens it on this machine. |
| conversation | Each agent's full conversation |
| commands | The commands Boat ran on the sandbox, without Harbor's own |

It only reads; it never touches a repo's index. `F5` lists again, and `F4`
closes it.

## Snapshots

Set up one sandbox the way you want every sandbox to start: create it with `n`
(say `env-test`), open a shell on it with `c`, and install your tools. Then
press `S` with it highlighted, and `s` in the dialog saves it under a name.
Boat captures it in the background, which can take minutes, and Harbor tells
you when it's ready. From then on, `n` offers that snapshot as a starting
point. `x` in the dialog deletes a snapshot after you type its name.

Boat doesn't offer saved snapshots during its free trial.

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
