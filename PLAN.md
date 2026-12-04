# Harbor plan

Harbor is a terminal UI that manages Boat and Sprites boxes and the agents that
run in them, grouped by workspace, from one screen, with one-key shortcuts.

## Terms

- **Sandbox**: a Boat cloud machine (`boat_sdk` `Sandbox`).
- **Agent**: a Boat conversation inside a sandbox (`boat_sdk` `Conversation`).
  Each conversation runs one harness (`claude`, `codex`, `pi`, and so on).

## Design

- One seam: `harbor/boat.py` wraps `BoatApi`. The app talks only to that
  class. Tests swap in a fake with the same methods.
- The SDK is synchronous. The app calls it from Textual thread workers and
  updates widgets with `call_from_thread`.
- Layout: one full-width view of the current pick (details, then contents or
  agent output) and a footer with every key. Search (ctrl+p or /) moves the pick.
- Shortcuts are single keys with no prefix. herdr uses a `ctrl+b` prefix
  chord for most actions; Harbor does not.

## Keys

| Key | Action |
|---|---|
| `d` | Dispatch: new sandbox, repo, provider, model, prompt in one form |
| `n` | New sandbox |
| `s` | Stop sandbox |
| `r` | Resume sandbox |
| `f` | Fork sandbox |
| `e` | Rename sandbox |
| `x` | Delete sandbox (type the id to confirm) |
| `a` | Task on the selected sandbox: repo, provider, model, prompt |
| `p` | Prompt the selected agent |
| `t` | Steer the running turn of the selected agent |
| `i` | Interrupt the selected agent |
| `c` | SSH into the sandbox |
| `o` | Open the sandbox desktop in a browser |
| `g` | Refresh now |
| `q` | Quit |

## Phases

1. **Scaffold.** `uv` package, MIT license, git remote, ruff, pytest.
   Verify: `uv run pytest` and `uv run harbor --help` pass.
2. **Boat seam.** `Boat` class over `BoatApi`, built from `BOAT_API_KEY` and
   `BOAT_BASE_URL`. A fake for tests.
   Verify: unit tests for the seam calls against a stub `BoatApi`.
3. **Sandboxes.** Tree of sandboxes with state, detail panel, auto-refresh,
   and the lifecycle keys `n s r f e x`.
   Verify: Textual pilot tests drive each key against the fake.
4. **Agents.** Conversations under each sandbox, event log for the selected
   agent, and the keys `a p t i`.
   Verify: pilot tests for new agent, prompt, steer, interrupt.
5. **Dispatch.** One form for repo, provider, model, and prompt. The repo is
   cloned by a per-sandbox setup script, so the account environment stays
   untouched.
   Verify: unit tests for the order and the dispatch flow; pilot tests for the form.
6. **Input.** `harbor dispatch` with flags, stdin or `--prompt-file`, and
   `--orders FILE.toml` fan-out. Orders carry `sandbox`, `env`, `files`, and
   `snapshot`. There is no default provider. An existing sandbox is resumed,
   then the repo is cloned with a command.
   Verify: CLI tests for each input path and every rejected input.
7. **Workspaces and Sprites.** Accounts (backend plus token env var) and
   workspaces (an account plus a label that owns boxes) in
   `~/.config/harbor/config.toml`. A neutral core (`Box`, `Agent`, `Line`,
   `Order`) with Boat and Sprites backends. On Sprites an agent is a
   self-stopping service that holds a task while the CLI runs.
   Verify: config, Sprites, and routing tests; the TUI tree shows every workspace.
8. **SSH, repo list, git profiles.** `c` authorizes the workspace key and runs
   `ssh` with a pinned host key. The repo field lists `gh repo list` per
   workspace. Each workspace names a gitconfig profile whose identity goes onto
   every box. Sidebar narrowed to 30%.
   Verify: unit tests plus a live Boat run (ssh with the pinned key, git email
   on the box).
9. **Search instead of a sidebar.** The tree is gone. ctrl+p or / searches
   workspaces, sandboxes, agents, and shells from the last refresh. The pick
   becomes current; the screen shows what is inside it, or the agent's output.
   Verify: pilot tests type into the palette and check the current pick.
10. **Workspace dashboard.** A workspace opens on metrics (sandboxes up,
    agents running, waiting on you, cost this month), a Running list, and a
    Needs attention list. Enter opens a row; escape steps back. The d form can
    target a running sandbox.
    Verify: rule tests for the attention order; pilot tests for Enter and escape.
11. **Act from the dashboard; shells inside Harbor.** The highlighted
    dashboard row is the target of every key. `c` runs ssh in a pty-backed
    console widget (pyte) inside the TUI; ctrl+] leaves it running.
    Verify: pilot tests for targeting and a local bash in the console.
12. **Finish.** Desktop open (`o`), error notifications, README.
   Verify: full test suite, ruff, CodeScene safeguard, then commit.

## Non-goals

- No local terminal panes. herdr already does that well.
- No secrets, environments, snapshots, or webhooks screens.
- No default provider. You choose the provider for every order.
- No secrets in the config file. Accounts name the env var that holds the token.
