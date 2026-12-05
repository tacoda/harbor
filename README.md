# Harbor

<!-- voice-register: informational -->

Harbor is a terminal UI for coding agents that run on [Boat](https://boat.dev).
Each agent gets exactly one sandbox, made when the agent starts and deleted
when you close it, so an agent's work and its machine never drift apart. A
sandbox stops itself once its agent sits idle (Boat's auto-stop), and Harbor
resumes it whenever you
need it again. One screen: the agent list on the left, and the highlighted
agent's results, artifacts, logs, and console on the right.

It doesn't manage local terminal panes (herdr already does that), and it doesn't
edit Boat environments, secrets, or webhooks.

## Install

```bash
uv tool install harbor-tui
curl -fsSL --create-dirs -o ~/.config/harbor/config.toml \
  https://raw.githubusercontent.com/tacoda/harbor/main/config.example.toml   # then edit it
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
# auto_stop_minutes = 30        # an idle agent's sandbox stops after this; 0 never stops
# snapshot = "base"             # new agents start from this saved snapshot
# environment = "tools"         # new agents' sandboxes join this Boat environment
# live_events = true            # receive Boat's webhooks and OTel (needs cloudflared)
# base_url = "https://boat.dev/api/v1"

# Each repo's own commands, from its codebase (usually make targets or scripts):
# [repo."tacoda/harbor"]
# setup = "make setup"          # runs in the clone before the agent starts
# serve = "make serve"          # runs the project for UAT
# port = 8000                   # where serve listens
# evidence = "make evidence"    # shows the change working; Harbor records the desktop
```

The `git` profile does two things. Its `user.name` and `user.email` go onto a
sandbox before an agent starts, so commits carry the right identity. Its
`core.sshCommand` key (`ssh -i ~/.ssh/id_tacoda`) is the key Harbor uses for
the console. Your private key never leaves your machine, and pushing from a sandbox
still uses Boat's GitHub access.

The repo list comes from `gh repo list` for each of `repo_owners`, or for your
own gh account when the list is empty.

## How an agent and its sandbox fit together

`n` starts an agent: pick a repo, a provider, and a model, and write the task.
Harbor then creates a sandbox just for it, sets your git identity there, clones
the repo, and starts the agent. The sandbox's labels remember the agent, its
task, and its repo, so Harbor knows them even while it's stopped.

The sandbox has an auto-stop timer (`auto_stop_minutes`, 30 by default). Boat
resets it while the agent works, so the sandbox stops only once the agent has
been idle that long, and the agent's changes stay on its disk. Harbor resumes
the sandbox by itself whenever something needs it up: prompting the agent,
opening the console, or looking at artifacts. Results and
logs read fine while it's stopped.

`x` deletes the agent's sandbox, after you confirm: `y` or the
**Delete sandbox** button deletes it, and `n`, `escape`, or `Enter` on **Cancel**
(which has focus) keeps it. If its repo has changes that aren't upstream yet,
the dialog names them, so you can have the agent push first (`p`: "commit this
on a branch and push it").

## Home

The inbox, then one line per agent, then live events when they're on. The
numbers live in the panel titles: the inbox title counts its items, and the
agents title says how many are working and what this month has cost.

**The inbox** sits right above the agents, oldest first. It holds
what needs you: an agent whose turn is over (it asks, or it waits), a sandbox
with an error or degraded health, and a finished snapshot save. With the inbox
highlighted, `p` prompts that agent in a dialog, `Enter`
opens the agent, and `x` dismisses the item. An item also leaves by itself once its cause
clears, for example when the agent starts its next turn. A dismissal lasts
until the next turn or event, and Harbor keeps it in
`~/.local/state/harbor/inbox.json`, so it survives a restart.

The agent list has one line per agent:

| Status | Meaning |
|---|---|
| `▲ …` | Its sandbox has an error, degraded health, or a failed setup |
| `● working` | The agent is at work |
| `? asks` | Its last reply ends in a question |
| `○ waiting` | Its turn is over and it waits for you |
| `◷ auto-stop soon` | Its sandbox's auto-stop is less than 15 minutes away |
| `, stopped` | Its sandbox is stopped; Harbor resumes it when you need it |

`n` starts an agent, `S` lists snapshots, `E` lists environments, `W` lists
webhooks, `C` copies what's highlighted, and `q` quits. Everything refreshes
every 5 seconds, and at once when a live event arrives.

`/` (or `ctrl+p`) opens the command palette. It finds agents and consoles, and it
runs commands: "new agent" and the other screens anywhere, plus the highlighted
agent's commands (prompt, steer, interrupt, delete, and the rest), offering only the
ones that fit what that agent is doing. It holds Harbor's commands and nothing
else.

## The highlighted agent

The right side follows the cursor in the agent list, or in the inbox. It has
six tabs: **Results** (`1`), **Transcript** (`2`), **Artifacts** (`3`), **Boat
log** (`4`), **Agent log** (`5`), and **Console** (`6`). Moving the cursor never
resumes a sandbox: artifacts load only when you open their tab. `Enter` on an
agent moves into its results, and `escape` goes back to the list. The keys act
on the highlighted agent, and the footer shows only the ones that fit what
it's doing:

| Key | Action | Shown |
|---|---|---|
| `p` | Prompt it, in a dialog | always |
| `t` | Steer its running turn, in a dialog | while it works |
| `i` | Interrupt it | while it works |
| `c` | Open a console on its sandbox | always |
| `w` / `v` | Show the Transcript or Artifacts | always |
| `l` / `a` | Show the Boat log or the Agent log | always |
| `o` | Open its sandbox's desktop in your browser | always |
| `b` | Save its sandbox as a snapshot | always |
| `u` | Serve its repo for UAT and show the URL | always |
| `e` | Gather evidence that its change works | always |
| `x` | Delete its sandbox | always |
| `C` | Copy the highlighted reply, artifact, or logs | always |
| `escape` | Back to the agent list | |

Agents always run in the background. `p` sends a follow-up prompt and `t`
steers a running turn, each in a dialog, and the reply lands in Results. To
approve, prompt it
("open a PR"); to deny, interrupt it (`i`) and delete its sandbox (`x`). With
no agent highlighted, the right side says how to start or pick one.

**Results** lists every reply the agent wrote, newest first. `Enter` opens one
whole.

**Artifacts** lists what the agent made on its sandbox, with a viewer:

| Artifact | What you see |
|---|---|
| diff | One per changed repo under `~`: commits not upstream yet, `git status`, and the full diff against the upstream branch |
| file | Each changed or new file in those repos, with syntax colors |
| image | Images from the last day under `~` and `/tmp`. `Enter` downloads one and opens it on this machine. |

`s` saves the highlighted one to `~/Downloads/harbor/`: a diff as
`<repo>.diff`, anything else under its own name. It only reads; it never
touches a repo's index. `F5` lists again.

**Transcript** is everything that leads up to the results: your prompts, the
agent's text, one line per tool call, steers, and errors. It loads the whole
session, then streams while the sandbox runs, so text appears as the agent
writes it.

**Boat log** is Boat's side: the sandbox's own events (ready, stopped, setup)
and the commands Boat ran on it, without Harbor's own. Boat keeps both while
the sandbox is stopped.

**Agent log** is the same session with what each tool returned under its call:
the text of the output, or a short summary when the output is a structured
result such as a file read. It streams the same way, and a tool call fills in
its output when that arrives. Boat stores the session, so the log reads fine
while the sandbox is stopped.

**The console** is a real terminal inside Harbor. Harbor authorizes your public
key on the sandbox, writes the host key Boat reports to
`~/.config/harbor/known_hosts`, and runs `ssh` with
`StrictHostKeyChecking=yes`. Every key goes to the console except `ctrl+]`, which
takes you back to Results. The console keeps running while you're elsewhere, so
`c` brings it back.

## UAT

`u` serves the highlighted agent's repo so you can test it by hand. Harbor
resumes the sandbox, runs the repo's `serve` command inside its clone (only if
nothing answers on its `port` yet), and hosts that port on a Boat public URL.
The URL carries a token, so only people holding the whole URL can open it;
share it with your testers, and press `C` to copy it. Set both under the repo's
table in the config:

```toml
[repo."tacoda/harbor"]
serve = "make serve"
port = 8000
```

## Evidence

`e` gathers evidence that the highlighted agent's change works, for any kind of
project: web, CLI, MCP server, TUI, or GUI. Web projects get this evidence
and manual UAT (`u`) on top.

If the repo has an `evidence` command in its table, Harbor runs it inside the
clone on the sandbox's desktop (`DISPLAY=:0`) and records the desktop to MP4
while it runs. The command can save its own files (a Chrome screenshot of a
page, a transcript) into `$EVIDENCE_DIR`, which is
`~/harbor-evidence/<time>/`. Harbor adds the command's output and a final
screenshot there.

Without an `evidence` command, `e` asks the agent instead, once its turn is
over: it uses its computer tools to show the change and saves screenshots, a
recording, and text into the same kind of folder.

Either way, the files show on the Artifacts tab, where `Enter` opens one and
`s` saves it to `~/Downloads/harbor/`.

## Saved snapshots

A saved snapshot is a sandbox frozen under a name, and a new agent can start from
one. `b` saves the highlighted agent's sandbox. Boat answers at once and
finishes in the background, which can take minutes for a running sandbox, so
Harbor checks every 10 seconds and tells you when it's ready or failed. Saving
under a name you already used replaces that snapshot once the new save is
ready.

`S` on Home lists every saved snapshot with its status, size, source, and age.
`Enter` on a ready one opens the new agent form with it chosen, and `x`
deletes one after you confirm.

A snapshot keeps everything on the sandbox's disk, cloned repos included, and
a sandbox started from it inherits the env of the sandbox it was saved from.
Keep API keys in a Boat environment, not in files on the image.

### Build a base image

The snapshot holds the tools; an environment holds the keys they need (see
Environments below).

1. Press `n`, leave the repo empty, and give the agent a task like "install
   rtk, graphify, and the CodeScene MCP server, then check each one runs".
   Or open its console with `c` and install things yourself.
2. When it's done, highlight it, press `b`, and save it as `base`.
3. Add `snapshot = "base"` to the config. Every new agent starts from it, and
   the form's snapshot field lets you pick another one or none.
4. To add a tool later, start an agent from `base`, install it, and save as
   `base` again.

## Environments

A Boat environment decides what a sandbox gets passed in: your GitHub access,
secrets, credentials, variables, and secret files. `E` on Home lists them with
their version, how many sandboxes use them, and what they pass. Harbor shows
names only: never a variable's value or a secret file's contents. `n` creates
one, which starts safe (its sandboxes get nothing of yours), and `x` deletes
one after you confirm.

`Enter` opens one:

| Key | Action |
|---|---|
| `a` | Set a variable. The value field is masked. |
| `f` | Write a secret file, read from a local file you name, so the contents are never typed or shown |
| `x` | Remove the highlighted variable or file |
| `s` | Turn "safe for third parties" on or off, after you confirm |
| `u` | Move its sandboxes to the latest version |

Every change makes a new version. A new agent joins the config's
`environment`, or the one you pick in the form, or Boat's default.

## Live events

Boat pushes sandbox lifecycle events (ready, error, degraded, recovered,
stopped) and per-sandbox gauges to a public HTTPS URL. With
`live_events = true`, Harbor starts a receiver on `127.0.0.1`, opens a
cloudflared quick tunnel to it, and registers the tunnel with Boat: one
webhook named `harbor-live`, and the OTel export. When Harbor quits, it
removes both. You need `cloudflared` (`brew install cloudflared`).

Home then shows a Live events panel, newest first, and each agent's line ends
with its sandbox's CPU and memory use. An event also refreshes Home at once,
instead of on the next 5-second poll.

The tunnel makes the receiver public, so Harbor checks everything that
arrives. A webhook needs Boat's signature and must be under 5 minutes old.
OTel needs a token Harbor makes for each run and keeps in memory. Harbor
refuses bodies over 1 MiB, and it never writes what it receives to disk or runs it.

Two limits. Boat has one OTel export per account, so if yours already goes
somewhere else (Datadog, Grafana), Harbor leaves it alone, tells you, and
uses only the webhook, which carries the events but not the gauges. OTel also
needs an API key with `account.admin`. And Harbor misses whatever Boat sends while
it's closed, though it still polls everything when it starts.

### Webhooks and the OTel export by hand

`W` lists every webhook on your account and the OTel export. Live events
manage Harbor's own `harbor-live` webhook; this screen is for your own
endpoints and for sending OTel to a vendor.

| Key | Action |
|---|---|
| `n` | Add a webhook for every sandbox event. Its signing secret shows once, with `C` to copy it. |
| `r` | Rotate the highlighted webhook's secret, after you confirm. The new one shows once. |
| `o` | Point the OTel export at an endpoint, with one optional header (hidden), like `dd-api-key=...`. Boat sends a test export, and Harbor tells you how it went. |
| `x` | Delete the highlighted webhook, or the export, after you confirm |

## The command line

`harbor agent` starts agents without the TUI, each with its own new sandbox.
Every order needs a provider:

```bash
harbor agent --repo tacoda/harbor --provider codex --model gpt-5 "fix the flaky test"
gh issue view 42 | harbor agent --repo tacoda/harbor --provider claude -
harbor agent --orders sprint.toml --provider claude
```

An order file lists many tasks as `[[order]]` tables with the same keys as the
flags (`prompt` or `prompt_file`, `repo`, `provider`, `model`, `snapshot`, `environment`). Flags act as
defaults. Harbor checks every order before it starts anything, starts up to 8
at once, prints one line per order, and exits with 1 if any failed.

## How the repo gets there

Before an agent starts, Harbor puts your prompt first and a note about the
clone after it, so previews show your words. Then it runs the git identity
commands and
`gh repo clone owner/name ~/name` (falling back to `git clone`) on its new
sandbox. If the repo has a `setup` command in the config, Harbor runs it next,
inside the clone (`cd ~/name && make setup`). If the clone or the setup fails,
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
