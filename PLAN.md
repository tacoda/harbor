# Harbor plan

Harbor is a terminal UI that manages Boat sandboxes and the agents that run in
them, from one screen, with one-key shortcuts.

## Terms

- **Sandbox**: a Boat cloud machine (`boat_sdk` `Sandbox`).
- **Agent**: a Boat conversation inside a sandbox (`boat_sdk` `Conversation`).
  Each conversation runs one harness (`claude`, `codex`, `pi`, and so on).

## Design

- One seam: `harbor/boat.py` wraps `BoatApi`. The app talks only to that
  class. Tests swap in a fake with the same methods.
- The SDK is synchronous. The app calls it from Textual thread workers and
  updates widgets with `call_from_thread`.
- Layout: Home lists agents (each with exactly one sandbox); an agent's view
  holds its results, artifacts, logs, and shell. Its keys act on the agent.
- Shortcuts are single keys with no prefix. herdr uses a `ctrl+b` prefix
  chord for most actions; Harbor does not.

## Keys

The README's key table is the current list.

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
12. **Simplify to Boat.** Sprites, accounts, and workspaces are gone; the
    config is flat. The dashboard is home over every sandbox. Panes replace
    the detail screen: shell panes (pty + pyte) and agent panes that stream
    Boat's events and take prompts, steers, interrupts (F8), and disconnects
    (F4). The TUI no longer creates sandbox + agent in one step: n, then a.
    Verify: pilot tests for panes, streaming, and keys; Code Health 10.0.
13. **Approvals, artifacts, inline conversation.** y/d approve or deny a
    waiting agent by replying; p sends feedback. The artifacts pane (v) lists
    diffs, changed files, images, conversations, and the commands Boat ran.
    Agent panes are gone: an agent row streams its conversation under the
    lists, with a message box. `harbor agent --boat` replaces dispatch.
    Verify: pilot and unit tests, plus live runs for streaming, ssh, and diffs.
14. **Message bar and Results.** The streaming panel is gone (it only held the
    last 50 events, so history fell off). A one-line message bar follows the
    highlighted agent; Results lists every reply agents wrote, newest first.
    Verify: pilot tests, plus a live read of real conversations.
15. **Home, sandbox view, agent view.** Home is a read-only global view: four
    numbers and one line per sandbox with badges. A sandbox's view holds its
    agents and a shell; its keys act on the sandbox. An agent's view holds
    Results and Artifacts with the message bar; its keys act on the agent.
    The panes grid is gone. Escape steps back one level.
    Verify: pilot tests for every screen and key.
16. **One sandbox per agent.** Agents are the main view. `n` creates an
    agent with its own sandbox (labels record the agent, task, and repo; an
    auto-stop timer that Boat resets while it works). Harbor wakes the sandbox
    when something needs it up. Closing an agent deletes its sandbox, after
    naming any unpushed changes. Tabs: Results, Artifacts, Logs, Shell.
    Verify: pilot tests, plus a live run (create, labels, sleep, wake, delete).
17. **Snapshots.** Save an agent's sandbox as a named snapshot, and start new
    agents from one. The first use is a base image: your tools, plugins, and MCP
    servers installed once, then every new agent starts with them. See below.

## Snapshots

Boat's trial blocked saved snapshots (`403 trial_saved_snapshots_not_allowed`).
The account is upgraded now. Commit `2f85e49` has the first, sandbox-first
version; this plan fits it to agents.

How a base image gets made:

1. `n` with no repo and a task like "install rtk, graphify, nWave, and the
   CodeScene MCP server, then check each one runs". Or open the shell (`c`) and
   install things by hand.
2. In that agent's view, `S` saves its sandbox as `base`.
3. Put `snapshot = "base"` in the config. Every new agent starts from it.
4. To improve the image, start an agent from `base`, add tools, and save as
   `base` again. Boat swaps in the new one once it's ready.

What Boat does (from the SDK docs): a save answers `202` at once with status
`saving`; a running sandbox takes a fresh capture first, which can run minutes.
`GET /saved-snapshots/{name}` settles at `ready` or `failed`. A sandbox made
`from` a snapshot starts from that exact state and inherits its source
sandbox's env unless the request passes its own.

Phases, each with tests and the Code Health gate:

a. **Boat layer.** `Snapshot` in core. `Boat.snapshots()`, `snapshot(name)`,
   `save_snapshot(sandbox_id, name)`, `delete_snapshot(name)`. `Order.snapshot`,
   and `start_agent` passes it as `var_from` and records it in a
   `harbor/snapshot` label. Names follow Boat's rule: 1-63 lowercase letters,
   digits, or dashes. Verify: unit tests against a fake API.
b. **Save from an agent.** `S` in an agent's view asks for a name (filled with
   the config's `snapshot`, else `base`), saves, then checks every 10 s for up
   to 20 minutes and notifies when it's `ready` or `failed`. The dialog says a
   snapshot keeps everything on the disk, cloned repos and files included.
   Verify: pilot tests.
c. **Start from a snapshot.** Config key `snapshot` is the default. The `n`
   form gets a snapshot field (ready snapshots, plus none). `harbor agent
   --snapshot NAME` and an order-file `snapshot` key. The agent's info line
   shows its snapshot. Verify: pilot and CLI tests.
d. **Snapshots screen.** From Home with `S` and from the palette: name, status,
   size, source, and age. `x` deletes one after a Confirm. `Enter` starts a new
   agent from it. Verify: pilot tests.
e. **Docs and a live check.** README section "Build a base image". Live:
   save `base`, start an agent from it, check the tools are there, time the save.

Status: a-d done (97 tests, Code Health gate passing). e: docs done; the live
check waits on a go-ahead, because a save costs storage.

Risks to check live:

- Whether a harness's config (`~/.claude`, `~/.codex`, MCP servers) lives on
  the sandbox disk, so a snapshot carries it.
- Secrets. A snapshot keeps the disk and the source's env. Put API keys in a
  Boat environment, not in files on the image.
- Whether an agent can be saved mid-turn, or only between turns.

## Next: environments, live events, and an inbox

Requested 2026-12-04: manage environments, webhooks, and OTel, and see the
webhook and OTel data in the TUI; and "an inbox pattern to easily manage agents
at the global level, as well as in the agent view." Built in this order, because
each one feeds the next.

18. **Environments (dropped 2026-12-05).** A screen (`E` on Home, and the palette) over Boat's
    environments: list them with their version, sandbox count, and what they
    pass in (GitHub, secrets, credentials). For one environment: set or remove
    a variable, write or remove a secret file, add or remove a repo, flip
    `safeForThirdParties`, create, delete, and upgrade its sandboxes to the
    latest version. Values never show on screen: `env_contents` is sensitive,
    so Harbor lists only keys, and input fields for values are masked. The `n`
    form and `harbor agent --environment` choose one for a new agent, and the
    config key `environment` sets the default. An environment pairs with a
    snapshot: the snapshot holds the tools, and the environment holds the
    keys. Verify: unit and pilot tests, then a live create, set, and delete on a
    throwaway environment.
    Status: done except the live check and repos. Adding a repo needs its
    `databaseId` from `GET /repos`, so the screen shows no repos yet.

19. **Live events (webhooks and OTel).** Boat pushes both to a public HTTPS
    URL. Chosen design (2026-12-04): a local receiver and a tunnel.
    - Harbor runs an HTTP server on `127.0.0.1` with three paths: `/webhook`,
      `/v1/logs`, and `/v1/metrics`. `cloudflared tunnel --url` gives it a
      public URL.
    - On start, Harbor registers that URL: one webhook (all six event types)
      and the OTel export. On quit, it removes both. If Harbor crashes, the
      next start replaces them, so stale URLs don't pile up (Boat allows 10
      webhook URLs).
    - Security: the tunnel makes this port public. Check every webhook's
      signature (the scheme is not in the SDK; read Boat's docs first). Give
      OTel a random per-run bearer token through the export's `headers`, and
      refuse anything without it. Cap body size. Never write a payload to
      disk or run anything from it.
    - Off by default: config `live_events = true` turns it on. Needs
      `cloudflared` and an API key with `account.admin` for the OTel part.
    - In the TUI: an Events tab on Home with the newest lifecycle events, and
      per-sandbox CPU and memory gauges from the metrics, shown on the agent
      line and in the agent's view.
    - A management screen (`W`) lists webhooks and the OTel export, with
      add, delete, test, and rotate-secret for webhooks you set up yourself.
    - Cost: events sent while Harbor is closed are lost. Harbor still polls
      state when it starts.
    Verify: receiver unit tests (good signature, bad signature, missing token,
    oversized body), pilot tests for the views, then a live run with the
    tunnel.
    Status: done except the live run: receiver, tunnel, registration, the Home
    events panel, load on the agent line and in its view, and the `W` screen. Boat's docs don't say whether OTLP
    comes as protobuf or JSON, so the receiver takes both; the live run will
    tell.

20. **Inbox (dropped 2026-12-05).** One list of what needs you. Decided 2026-12-04:
    - What lands in it: an agent whose turn is over (it asks, or it waits),
      a sandbox with an issue (error, degraded, failed setup), a degraded or
      error live event not yet followed by recovered or ready, and a finished
      snapshot save.
    - How an item leaves: by itself when its cause clears (you approve, deny,
      or send feedback, so a new turn starts; the sandbox recovers), or when
      you dismiss it with `x`. Dismissals live in
      `~/.local/state/harbor/inbox.json`, keyed so that a new turn or a new
      event makes a new item.
    - Home: the inbox on top, oldest first, hidden when empty. On an item:
      `y` approve, `d` deny, `p` feedback, `Enter` opens the agent, `x`
      dismisses. The "waiting on you" card becomes "in inbox".
    - An agent's view: `]` opened the next agent with an item (dropped 2026-12-05).
    Slices: a. the rules (pure, tested); b. Home panel, keys, and card;
    c. `]`, snapshot items, and the dismissal file.
    Status: done (167 tests, Code Health gate passing).

21. **One screen.** Requested 2026-12-05. The full-screen agent view is gone.
    Home has the cards, inbox, agent list, and live events on the left, and
    the highlighted agent's details on the right as widgets (Results,
    Artifacts, Logs, Shell, and the message bar). The agent keys live on the
    app and act on the highlighted agent, on Home only, in the state they fit.
    Each agent keeps its own shell while the cursor is elsewhere. A refresh
    never moves the details: only your own cursor does. `b` now saves a
    snapshot (`S` lists them), and the global refresh (`g`) is gone, since Home
    polls every 5 seconds. Status: done (168 tests, gate passing).

Keys, 2026-12-05: approve, deny, continue, and steer are gone. Follow-ups go
through the prompt bar (`p`), which also steers a running turn; approving is a
prompt ("open a PR"), and denying is interrupt (`i`) plus delete (`x`).

Environments, 2026-12-05: dropped from the app. Every sandbox uses the
default Boat environment (`base`). Saved snapshots stay; saving under a name
that exists replaces it once the new one is ready, so there's one per name.
Logs left the UI the same day: they're saved to
`~/.local/state/harbor/logs/<sandbox>/` instead.

The workflow, 2026-12-05 (Ian): send an agent some information and let it run
in the background; give it feedback when it needs it; prompt it again whenever;
repeat until the task is done, then delete the agent and its sandbox. Aborting
a change is just deleting. The TUI shows and manages this; quitting it leaves
the agent running in the cloud, or its sandbox stops itself once the agent sits
idle. Following from that, the same day:

- The inbox is gone. The agent list's status says who needs you: `? needs you`
  (bold yellow) when its last reply asks something, `✓ done` (bold green) when
  its turn is over, `● working`, `✗ <issue>`, and `■ no agent`.
- Evidence is gone (`e`, the evidence command, `~/harbor-evidence`): the agent
  skill that drives a change gathers its own evidence.

## Next: the command line does what the TUI does

`harbor agent` only starts agents. To manage them without the TUI, add:
`harbor agents` (list with the same status words), `harbor prompt <agent>
"..."` (resumes a stopped sandbox), `harbor steer`, `harbor interrupt`,
`harbor results <agent>` (the replies, newest first), `harbor delete <agent>`
(saves the logs first), and `harbor snapshot <agent>` (the new base). An agent
is named by its sandbox name, id, or a unique prefix of it. Status: done.

## Queued (requested 2026-12-05, not started)

22. **Terminology follows Boat.** From docs.boat.dev/concepts: states show as
    Boat's CLI shows them (`archived` is "stopped", `archiving` "stopping",
    `provisioning` "starting"); "asleep" became "stopped", "wake" became
    "resume", "sleeps soon" became "auto-stop soon", a named snapshot is a
    "saved snapshot", "stop the agent" became "interrupt" (`i`, since Boat's
    "stop" means the sandbox), "close agent" became "delete" its sandbox, and
    "feedback" became "prompt". "Agent" stays: Boat's docs use it. Config keys
    are unchanged. Status: done.
23. **Download artifacts.** `s` on the Artifacts tab saves the highlighted
    diff, file, or image to `~/Downloads/harbor/`. Status: done.
24. **UAT and evidence, for every kind of project.** Requested 2026-12-05.
    Web projects are the main case, but there are also CLIs, MCP servers,
    TUIs, GUIs, and more. Every kind gets generated evidence; web projects get
    manual UAT as well, on top of their evidence. Two parts:
    - Manual UAT for web projects (in addition to their evidence): run the repo's serve command on the
      sandbox and host its port with Boat's default, token-gated public URL
      (`host_port`, not `public: true`). Harbor shows the URL, with `C` to
      copy it.
    - Evidence for every kind, web included: Harbor (or the agent) produces
      artifacts that show the change working, such as screenshots.
      They land in the Artifacts tab and can be downloaded (item 23).
    Status: done. `u` serves for manual UAT behind Boat's default
    token-gated URL. `e` gathers evidence: the repo's `evidence` command,
    run on the desktop under `ascii-record-desktop` with `EVIDENCE_DIR` set,
    or, without one, a prompt asking the agent to show its change with its
    computer tools (decided 2026-12-05). Files land in
    `~/harbor-evidence/<time>/` and on the Artifacts tab. Not yet checked
    live: which screenshot tool the sandbox has (`import` or `scrot`).
    To research before building: what Boat offers for capture (desktop
    streaming can drive and record the desktop to MP4; check for
    screenshots), and one capture recipe per kind. For example: a browser
    screenshot of the hosted URL for web, a terminal recording or rendered
    transcript for a CLI or TUI, a request and response log for an MCP
    server, and a desktop screenshot for a GUI. Where each recipe lives: the
    per-repo config (item 25), likely an `evidence` command per repo.
25. **A setup command per repo.** Decided 2026-12-05: each repo has its own
    setup command, a script or a task (usually `make`) in the codebase.
    Harbor runs it after the clone, before the agent starts, and a failure
    stops the start the way a failed clone does. Where Harbor learns the
    command: a per-repo table in the config, like
    `[repo."tacoda/harbor"]` with `setup = "make setup"`, `serve = "make
    serve"`, and `port = 8000`, which also feeds phase 24. (The table is
    `repo`, not `repos`, because `Settings.repos()` is the gh repo list.)
    Status: setup done; serve and port wait for phase 24.

26. **The base image, again.** Decided 2026-12-07: the per-start `setup` script
    is gone; saved snapshots come back as the way every new agent starts with
    its tools. The image keeps a definition, not in the config but in a repo:
    `base = "~/base.sh"` names a shell script, and `harbor base` (or the
    palette's "rebuild base image") builds it: a fresh agentless sandbox runs
    the script through Boat's own background `setupScript` (no 600 s ceiling),
    then the snapshot replaces the old one once ready, and the sandbox is
    deleted. The image is always saved as the snapshot named `base`, whatever
    `snapshot` in the config points agents at. There is no
    save-a-running-sandbox flow (`b` is gone): update the script, build again. `S` lists, deletes, and starts agents from snapshots;
    the form and `--snapshot` choose one or none. PATH: every create sends the
    sandbox a full PATH (Boat's default plus `/home/user/.local/bin`,
    `~/.cargo/bin`, `~/go/bin`), so tools need no symlink; the README's example
    script sets `npm config set prefix ~/.local` for npm's global bin.
    Credentials travel as env variables only: the forwarded `env` vars ride at
    create, and the build refuses to save a snapshot whose disk holds
    well-known credential files. Verify: unit and pilot tests; live check of
    the PATH override and one real build still open.

27. **The desktop app.** Decided 2026-12-13: Harbor gets a GUI for the same
    agents, not a second product. The stack is PySide6 (Qt 6) with a Qt Quick
    shell, because it runs in Harbor's own Python process (no bridge service,
    no second language), paints on the GPU, and gives the window a native menu
    bar, system font, and title bar. One seam stays: QML talks to a `Bridge`
    object, which calls the existing `harbor.boat.Boat` class. The screen
    follows the TUI: every agent on the left with the same status words (error,
    working, needs you, done, stopped), and Conversation (Replies or the full
    transcript), Artifacts, and Console on the right. Artifacts load only when
    their tab opens; the console
    is a pty plus pyte painted into the window, so it is the same `ssh` session
    the TUI runs. Menus are built in Python because QML `MenuBar` gets its own
    context; the window palette is PLEXUS's dark slate moved to blues and
    purples, with white, near-black, and a small warm yellow. On macOS the
    menu bar is native; `scripts/install-macos-app.sh` wraps the checkout in
    `~/Applications/Harbor.app` for a real Dock name and icon.
    Verify: bridge and support unit tests, a QML smoke test with no warnings, a
    real pty test, and screenshots of each screen and sheet.

28. **Orders, schedules, settings, and icons.** Decided 2026-12-13: the desktop
    app manages one persistent order list at `~/.config/harbor/orders.toml`.
    Every order starts its own agent and sandbox. Any order can run now, the
    whole enabled list can run now, and either one order or the whole list can
    carry a recurrence (`every 24h` or `at 09:00` on chosen days). An order can
    depend on other orders: the graph is validated as a DAG and refused on a
    cycle, dependencies run first, and a dependent starts only after its
    dependency's agent has finished its turn. The desktop window runs due orders
    while open; `harbor orders daemon` runs them unattended. One machine keeps
    one scheduler through a lock file. The CLI can list, run one, run all, and
    daemonize the same list. Settings and defaults have a GUI: `Settings…` edits
    the config, including `default_provider`, `default_model`, and
    `provider_choices`; the new-boat and new-order forms show a provider select
    and leave the model input blank so Boat uses the harness default.
    `default_model` remains the CLI fallback. A separate `gh_config` keeps Harbor's GitHub
    account out of the main gh login, and a missing token names the exact
    profile login command. Icons are Lucide-style line SVGs tinted
    through one QML image provider. Verify: schedule/orderlist/config/CLI/bridge
    tests; focus and cancel QML tests; screenshots of every view.

29. **The harbor view.** Decided 2026-12-13: the desktop app gets a whole-fleet
    harbor view. A boat is one agent and its sandbox; the window says boat
    everywhere. The map is a realistic chart: green shore and paved yards, a shipyard with
    sheds, cranes, containers and a dry dock; a concrete quay with a transit
    shed, dockmaster's office, bollards and lamps; timber slipways on finger
    piers; a stone breakwater with a lit walkway and lighthouse; channel buoys;
    a wooded headland and coastguard station. It is animated: water shimmer,
    bobbing wakes, pulsing mast lights, and a sweeping light. Every boat has the same silhouette; its berth
    and mast light carry the state, a harness monogram sits on the sail, a
    stable repo pennant at the bow, and a clock appears when the sandbox will
    auto-stop soon. Hovering gives a compact card; clicking opens a right-hand
    inspector with the full state, latest reply, and actions, while the map
    narrows. Each area has a small `…` action that lists its boats and offers
    the area's own move: launch from the open sea or shipyard, inspect a waiting
    boat on the quay, a docked boat, an error in the dry dock, or a stopped boat
    in the anchorage. The standard boats view remains one button, menu item, or
    shortcut away. An empty fleet is just an empty harbor with a dockmaster's
    notice on the quay and a Launch a boat button, not a separate no-boats page. The large anchor watermark and the
    Control Plane subtitle are gone; the primary buttons are solid, not
    gradient. Verify: harbor-zone support tests, bridge harborBoats/fleetLoaded
    tests, QML smoke tests, and screenshots of the populated, inspected, hovered,
    and empty harbor.

## Remaining

- Live check of `codex` agents (only `claude` has run live).


## Non-goals

- No local terminal panes. herdr already does that well.
- No default provider. You choose the provider for every order.
- No secrets in the config file. `token_env` names the env var that holds the token.
