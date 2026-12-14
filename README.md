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
edit Boat environments or secrets. Every sandbox uses your default Boat
environment (`base`).

## Install

```bash
uv tool install harbor-tui
curl -fsSL --create-dirs -o ~/.config/harbor/config.toml \
  https://raw.githubusercontent.com/tacoda/harbor/main/config.example.toml   # then edit it
export BOAT_API_KEY=...    # https://boat.dev/dashboard?tab=api-keys
harbor
```

To run from a clone instead, use `uv run harbor`.

## The desktop app

Harbor also has a desktop window. It shows the same fleet and the same status
words as the TUI, over the same Boat seam. In the window, each agent and its
sandbox is a **boat**: one unit with one task, one repo, and one machine. The
right side has three tabs: Conversation (Replies or the full transcript),
Artifacts, and Console.

```bash
uv tool install 'harbor-tui[gui]'
harbor gui
```

The window is PySide6 (Qt 6) with a Qt Quick shell. It runs in the same Python
process as the rest of Harbor, so there is no second service or language. Qt
Quick paints on the GPU, the window uses the system font and the native macOS
menu bar, and the Console tab is a real pty-backed terminal inside the app. The
palette is PLEXUS's dark slate moved to blues and purples, with white type, a
near-black shell, and a small warm yellow for what needs you.

The left side lists every boat. `needs you` is yellow, `working` is blue,
`done` is quiet white, an error is red, and a stopped sandbox says so. The
right side follows the cursor and opens on Conversation. Icons are Lucide-style
line icons, adapted from [Lucide](https://lucide.dev) (ISC), and tinted to the
palette. Settings (`⌘,`) edits the config, including the default harness and
model and each repo's commands.

### The harbor view

`⇧⌘H` (or the **Harbor** link in the sidebar foot) opens the harbor view: every
boat is one agent and its sandbox in one night harbor. The chart is drawn as a
working harbor, not a set of boxes: green shore and paved yards, shipyard sheds,
cranes, container stacks and a dry dock; a concrete quay with a transit shed,
dockmaster's office, bollards and lamps; timber slipways on finger piers; a
stone breakwater with a lit walkway and a lighthouse; a channel with red and
green buoys; and a wooded headland with a coastguard station. The water has
depth shading, ripples, glints, foam and lamp reflections. The map is animated
— working boats bob and leave a wake, mast lights pulse, and the lighthouse
sweeps its beam. The boats are the same silhouette; a small mast light and the
boat's berth carry its state.

| Berth | State | Light |
| --- | --- | --- |
| open sea | working | blue |
| quay | needs you | yellow |
| docks | done, docked | white |
| dry dock | error, degraded health, or failed setup | red |
| anchorage | stopped sandbox | muted |
| shipyard | building base or no crew | purple |

Hover a boat for a card with its task, repo, harness and model, cost, and age.
Click it to open the inspector on the right: the boat stays highlighted, the
map narrows, and the panel shows the full state, the latest reply, and actions
for Prompt, Steer, Interrupt, Console, Conversation, Artifacts, and Delete.
The **Conversation**, **Console**, and **Artifacts** buttons open that boat in
the full view.

Three more things are visible on the boat itself, because they help at a
glance:

- a **harness monogram** on the sail (`PA` for prime-agent, `OC` for opencode,
  `PI` for pi, and so on);
- a small **repo pennant** at the bow, in a stable color per repo;
- a **clock** when the sandbox will auto-stop soon.

Each area has its own `…` action. It lists the boats in that area, and it can
launch a boat from the open sea or the shipyard, inspect the next waiting boat
on the quay, a docked boat, an error in the dry dock, or a stopped boat in the
anchorage.

If there are no boats, the harbor is simply empty. A dockmaster's notice on the
quay says so, with a **Launch a boat** button. There is no separate no-boats
page. The TUI and CLI keep the word *agent* for the same pair; the desktop app
calls the pair a *boat*.

### A macOS app bundle

For a real Dock entry, app name, and icon:

```bash
scripts/install-macos-app.sh
open ~/Applications/Harbor.app
```

The bundle wraps this checkout with `uv run --project`, so it is a developer
convenience, not a signed distributable. `HARBOR_APP=/path/to/Harbor.app` puts
it somewhere else.

## Config

Every key is optional, and the file never holds a secret:

```toml
token_env = "BOAT_API_KEY"      # the env var that holds your Boat API key
git = "~/.gitconfig-tacoda"     # a gitconfig profile file
repo_owners = ["tacoda"]        # where the repo list comes from
# gh_user = "tacoda"            # gh account to list repos as
# gh_config = "~/.config/gh-tacoda"  # a separate GH_CONFIG_DIR for gh
# ssh_key = "~/.ssh/id_tacoda"  # override the profile's key
# auto_stop_minutes = 30        # an idle agent's sandbox stops after this; 0 never stops
# default_provider = "prime-agent"              # default harness for a new boat or order
# default_model = ""            # optional CLI model; blank uses Boat's harness default
# provider_choices = ["prime-agent", "opencode", "pi"]  # harnesses the forms offer
# env = ["CS_ACCESS_TOKEN"]     # env vars copied from your shell onto every sandbox
# snapshot = "base"             # the saved snapshot new agents start from (see "The base image")
# base = "~/base.sh"            # the script that builds it, run by `harbor base`
# live_events = true            # refresh at once on Boat's webhooks (needs cloudflared)
# base_url = "https://boat.dev/api/v1"

# Each repo's own commands, from its codebase (usually make targets or scripts):
# [repo."tacoda/harbor"]
# setup = "make setup"          # runs in the clone before the agent starts
# serve = "make serve"          # runs the project for UAT
# port = 8000                   # where serve listens
```

The `git` profile does two things. Its `user.name` and `user.email` go onto a
sandbox before an agent starts, so commits carry the right identity. Its
`core.sshCommand` key (`ssh -i ~/.ssh/id_tacoda`) is the key Harbor uses for
the console. Your private key never leaves your machine, and pushing from a sandbox
still uses Boat's GitHub access.

The repo list comes from `gh repo list` for each of `repo_owners`, or for your
own gh account when the list is empty. The form's repo field starts on
none; if you open it before `gh` answers, the list fills in when it does.
If `gh_user` names an account that `gh` is not logged in to, Harbor says so
instead of failing silently. To keep a separate GitHub profile for Harbor:

```bash
env -u GITHUB_TOKEN -u GH_TOKEN GH_CONFIG_DIR=~/.config/gh-tacoda gh auth login
```

Then set `gh_config = "~/.config/gh-tacoda"` and, when you want that account
inside the profile, `gh_user = "tacoda"`. This keeps Harbor's GitHub account
out of your main `gh` login and works the same when the app is launched from
Finder.

`default_provider` and `provider_choices` control the new boat and order forms.
The model field starts blank, so Boat uses the harness default; type a model to
override it. `default_model` is only the CLI's fallback when `--model` is omitted.

## How an agent and its sandbox fit together

`n` starts an agent: pick a repo, a provider, and a model, and write the task.
Harbor then creates a sandbox just for it — from the snapshot named in the
config, when there is one — sets your git identity there, clones the repo,
runs the repo's own setup command, and starts the agent. The sandbox's labels
remember the agent, its task, and its repo, so Harbor knows them even while
it's stopped.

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

Two lines per agent, then live events when they're on. The agents title says
how many are working and what this month has cost. The status makes it obvious
which agents need you:

| Status | Meaning |
|---|---|
| `✗ …` | Its sandbox has an error, degraded health, or a failed setup |
| `● working` | The agent is at work |
| `? needs you` | Its turn is over and its last reply asks you something |
| `✓ done` | Its turn is over: read the result, then prompt it again or delete it |
| `◷ auto-stop soon` | Its sandbox's auto-stop is less than 15 minutes away |
| `, stopped` | Its sandbox is stopped; Harbor resumes it when you need it |
| `◌ building base` | A builder sandbox is running the base script (see "The base image") |
| `■ no agent` | The sandbox has no agent yet |

`n` starts an agent, `C` copies what's highlighted, and `q` quits. Everything refreshes
every 5 seconds, and at once when a live event arrives.

`/` (or `ctrl+p`) opens the command palette. It finds agents and consoles, and it
runs commands: "new agent" and the other screens anywhere, plus the highlighted
agent's commands (prompt, steer, interrupt, delete, and the rest), offering only the
ones that fit what that agent is doing. It holds Harbor's commands and nothing
else.

## The highlighted agent

The right side follows the cursor in the agent list. It has
four tabs: **Results** (`1`), **Transcript** (`2`), **Artifacts** (`3`), and
**Console** (`4`). Moving the cursor never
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
| `o` | Open its sandbox's desktop in your browser | always |
| `u` | Serve its repo for UAT and show the URL | always |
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
| document | PDFs, Office/OpenDocument files, and text documents from the last day under `~` and `/tmp`. Text documents show in the viewer; the rest open in their own app. |

`s` saves the highlighted one to `~/Downloads/harbor/`: a diff as
`<repo>.diff`, anything else under its own name. It only reads; it never
touches a repo's index. `F5` lists again.

**Transcript** is everything that leads up to the results: your prompts, the
agent's text, one line per tool call (a skill shows its name, like `⚙ Skill ·
nw-deliver`, and a subagent its type and task), steers, and errors. It loads the whole
session, then streams while the sandbox runs, so text appears as the agent
writes it.

**Logs** stay out of the way: Harbor saves them to
`~/.local/state/harbor/logs/<sandbox>/` each time an agent's turn ends, and
once more just before you delete its sandbox. `agent.log` is the whole session
with what each tool returned, and `boat.log` is the sandbox's own events and
the commands Boat ran.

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

## The base image

Every new agent gets its own sandbox, and without a snapshot that sandbox
starts empty. A base image changes that: one saved snapshot with your tools,
plugins, and MCP servers already installed, so every new agent starts with
them and its sandbox is ready in seconds.

The image has a definition, a shell script you keep in a repo:

```toml
snapshot = "base"        # every new agent starts from this snapshot
base = "~/base.sh"       # the script that builds it; `harbor base` runs it
env = ["CS_ACCESS_TOKEN"]
```

`harbor base` always saves the image as the snapshot named `base`, so the name
lines up with the script and every new sandbox can re-use it. `snapshot = "base"`
in the config is what points new agents at it.

```bash
# ~/base.sh: runs as the sandbox user on a fresh, empty sandbox
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
uv tool install graphifyy nwave-ai
npm config set prefix ~/.local   # npm's global bin lands on the PATH too
npm install -g @codescene/codehealth-mcp oh-my-mermaid@0.2.0
claude mcp add --scope user --transport http context7 https://mcp.context7.com/mcp
```

Run `harbor base` (or the palette's "rebuild base image") to build it: a fresh
sandbox runs the script, and when it's done Harbor saves the sandbox as
`base`. Saving under a taken name replaces the snapshot once the new one is
ready, so you keep exactly one. The build takes minutes — Boat runs the script
in the background, so the 600-second command ceiling doesn't apply. When the
script fails, the builder sandbox stays up so you can open its console and see
why; delete it and try again after fixing the script.

To change the image, edit the script and build again. Pin the versions you
care about, so a rebuild reproduces the image you tested. `S` lists every
saved snapshot with its status, size, and age; `x` deletes one after you
confirm, and `Enter` starts a new agent from a ready one.

`env` lists names, never values. When an agent starts, Harbor reads each one
from your shell and sends it to Boat as the sandbox's env, so the agent and
its MCP servers see them. If one is unset, nothing starts and Harbor names
the missing variable. The values never touch the config file. Keep it that
way on the image too: Harbor checks the builder's disk for credentials before
it saves the snapshot, and refuses when it finds them — credential stores
(`~/.aws/credentials` and friends) fail on existence, and config files
(`~/.npmrc`, gh's `hosts.yml`, docker's `config.json`) fail only when they
hold a token. A snapshot copies the whole disk, so a token saved during the
build would ride along into every agent's sandbox.

Every sandbox's PATH carries the usual tool dirs (`~/.local/bin`,
`~/.cargo/bin`, `~/go/bin`) without a symlink, so anything installed there
just runs.

## Live events

Home polls Boat every 5 seconds. With `live_events = true`, it also refreshes
the moment a sandbox changes state (ready, error, degraded, recovered,
stopped). Harbor starts a receiver on `127.0.0.1`, opens a cloudflared quick
tunnel to it, and registers the tunnel with Boat as one webhook named
`harbor-live`. When Harbor quits, it removes the webhook. You need
`cloudflared` (`brew install cloudflared`).

The tunnel makes the receiver public, so every webhook needs Boat's signature
and must be under 5 minutes old. Harbor refuses bodies over 1 MiB, and it
never writes what it receives to disk or runs it. Harbor misses whatever Boat
sends while it's closed, but it still polls everything when it starts.

## The command line

`harbor agent` starts agents without the TUI, each with its own new sandbox.
A provider comes from the flags, the order file, or `default_provider` in the
config:

```bash
harbor agent --repo tacoda/harbor --provider codex --model gpt-5 "fix the flaky test"
gh issue view 42 | harbor agent --repo tacoda/harbor --provider claude -
harbor agent --orders orders.toml --provider claude
```

An order file lists many tasks as `[[order]]` tables with the same keys as the
flags (`prompt` or `prompt_file`, `repo`, `provider`, `model`, `snapshot`).
Flags act as defaults. Harbor checks every order before it starts anything,
starts up to 8 at once, prints one line per order, and exits with 1 if any
failed.

`harbor base` builds the base image from the config's script (see "The base
image"). `harbor orders` manages the persistent order list described under
"The desktop app".

The same commands manage agents after they start, so you can work without the
TUI at all. Quitting the TUI leaves agents running in the cloud, and the
command line sees exactly what the TUI sees. Name an agent by its sandbox name,
its id, or a unique prefix of the name:

```bash
harbor agents                          # each agent with the TUI's status words
harbor prompt agent-bump "yes, push it and open a PR"
gh pr view 7 --comments | harbor prompt agent-bump -
harbor steer agent-fix "use the v2 API instead"
harbor interrupt agent-fix
harbor results agent-bump              # the newest reply; --all for every one
harbor delete agent-bump               # asks first; --yes skips that
```

`prompt` resumes a stopped sandbox first. `steer` and `interrupt` need a working
agent. `delete` saves the agent's logs before it deletes the sandbox. A command
exits with 2 when the agent's name matches nothing or more than one, and with 1
when Boat refuses.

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
