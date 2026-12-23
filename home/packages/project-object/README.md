# System-wide Project Object

## Starting idea

A project should exist as a system-wide object rather than separately inside each application or tool.

## What is a project?

_To define together._

## What belongs to a project?

_To define together._

## Surfaces

Places where a project might appear or be used:

- Desktop
- Terminal
- Agents
- Notes
- Other applications

## Current implementation

The working slice is a native, keyboard-first Hyprland project picker:

```text
Super+P
```

[`bin/project-picker`](bin/project-picker) is a lightweight toggle client for the preloaded GTK4/libadwaita interface in [`bin/project-picker-gui`](bin/project-picker-gui). It dismisses a visible picker or wakes the persistent hidden process, avoiding both duplicate windows and repeated GTK startup cost. Project creation keeps directory selection inside the picker: type path fragments to filter `fd`-discovered directories, use arrows or `Ctrl+J` / `Ctrl+K`, and press `Enter` to select; exact existing paths are also accepted. Each project is a collapsible, workspace-status-neutral header containing an explicit **Project workspace** row followed by its stream rows. The header omits workspace counts and aggregates live Pi agents in open project/stream workspaces with independent indicators: an animated yellow spinner when any open scope has a working agent and a green dot when an open scope has idle/settled agents and no working agents in that same scope. An idle session in a still-working scope does not contribute a green dot. Both appear when separate working and settled scopes coexist, with the green dot before the spinner; neither appears when no open scope has a live agent. Stream-registry error warnings remain visible on the header. On explicit workspace rows, indicators sit at the right edge: a filled green dot means that exact workspace is open with no actively working attached Pi agent, an animated yellow spinner means that exact scope's attached Pi agent is actively working, and a hollow grey dot means closed. Pressing `Space` opens an instant context inspector beside the list. Agents prepare a validated plain-language **Current** and **Next** brief while they are already working, plus an explicit `review`, `decision`, `action`, or `none` attention state; opening the inspector never invokes a model. `d` reveals the underlying bounded worklog detail, and older events fall back to compact worklog/TODO previews. A collapsed project header previews a scope requesting attention first, then settled or active work, then the most recently recorded project or stream context. Selection only previews, while `Enter` remains the sole workspace-switch action. `n` selects the next open scope with an idle/settled agent and no working agents, moving forward from the current selection and wrapping at the end; it expands the destination project, clears any search hiding the target, and centers the highlighted destination vertically (bounded by the list ends). Closed scopes and worklog attention flags without settled live agents are not next-attention targets. The persistent picker preloads context, refreshes every scope while visible so project and stream briefs do not remain stale, and keeps its open state across daemon replacement. Expansion and selection likewise survive hiding and reopening within the Hyprland session. Refreshes retain unchanged row widgets in place, so expanding or collapsing projects does not restart their working spinners. The active Hyprland workspace uses a slim row-edge marker, independently of the keyboard selection highlight. When shown, the picker is moved to the workspace that was active when requested and remains pinned across workspace changes until dismissed. The UI also provides integrated search, project and stream creation, and focus-independent keyboard navigation. The original curses interface remains available as [`bin/project-picker-tui`](bin/project-picker-tui) for fallback and backend reuse.

Global shortcuts:

- `Super+P` — toggle the project picker
- `Super+X` — from an active project or stream workspace, open the picker’s safe close confirmation for that workspace
- `Super+n` — open the most recently finished waiting chat outside the current workspace, without showing the picker (LIFO, by completion time rather than picker order). A workspace qualifies only when open with an idle live agent and no working agents. Visiting never consumes an entry: there is only working or waiting, not a separate visited state. Sending another message makes the agent working and excludes that workspace until it settles again; a new reply moves it to the top. Working, closed and dead scopes are excluded. Waiting agents without completion history remain eligible behind timestamped replies, with deterministic ties. If only the current workspace is waiting, or none qualify, notify “No other waiting chats”. The list is rebuilt from live activity, including after picker replacement; obsolete consumption-state files are no longer read or written. Green dots and worklog attention are unchanged.
- `Super+Shift+n` — retain the existing reverse cycling through settled-agent workspace targets, wrapping at the start; outside a managed workspace, start at the last qualifying target. This is not stack undo. Picker `n` likewise retains its selection-only cycling behavior.

Both shortcuts show a transient top-centre **Project · Stream** label (just **Project** for the main workspace) for 1.5 seconds after a successful jump. Rapid cycling replaces the label, without notification history or focus changes. This reuses the installed libnotify/Mako service; ordinary notification styling remains unchanged. Navigation labels stay visible during Do Not Disturb; ordinary notifications remain silenced.

Picker controls:

- `j` / `k` or `↑` / `↓` — navigate in normal mode, wrapping between the first and last visible entries
- `gg` / `G` — jump to the first or last visible entry
- `/` — enter search mode and filter projects and streams
- `Ctrl+J` / `Ctrl+K` — navigate while searching, wrapping between the first and last visible entries
- `Tab` — expand or collapse the selected project
- `Space` — show or hide the selected scope's context inspector without switching workspace
- `n` — jump to the next project or stream explicitly requesting review, a decision, or an action; legacy idle agents remain a fallback
- `d` — show or hide detailed worklog evidence inside the open inspector
- `Enter` — expand or collapse a project header, or open/focus the selected project or stream workspace
- `Ctrl+N` — create a project
- `Ctrl+Shift+N` — create a stream under the selected project
- `r` — resume the selected stream’s latest Pi chat
- `x` — safely close the selected explicit workspace row after confirmation
- `a` — archive the selected stream or project header after confirmation. Stream rows expose the shortcut in their hover tooltip, without an archive button or icon. Stream archiving snapshots and closes only that workspace (including running agents), retaining artifacts, history, Pi sessions, and managed worktrees/branches; project archiving closes its project and stream workspaces. Cancel is the default.
- `Esc` — leave search or close the picker

### Waybar agent counters

Waybar shows **● N  ● M**: yellow for live working Pi agents and green for live settled agents in open project/stream workspaces; each zero is grey. Green counts agents only when nobody in their exact scope is working, matching picker green-dot eligibility. Both count agents, not scopes, so two settled agents in one fully settled stream contribute two green; an idle agent sharing a working stream contributes neither green nor yellow. Click to toggle the project picker. The one-second JSON query is `project-picker-tui --working-agents-waybar`, sharing the picker's validated activity reader (registered, unarchived scopes; matching live process start time and scope environment). Dead, stale, closed, and archived agents do not count. Failed registry/compositor queries show **● ?  ● ?**, not misleading zeros. The query does not initialize scope files, migrate session files, or switch focus.

### Picker briefing protocol

The persistent picker sends a normal-priority **Project · Stream — ready** desktop notification when agents finish in an open workspace and its indicator becomes green: at least one attached agent is idle, and none is still working in that scope. Ordinary completion counts; no worklog entry or explicit `review`/`decision`/`action` flag is required. Alerts wait for Pi's final `agent_settled` boundary, not intermediate tool calls or automatic retries. Completion markers in the existing activity records preserve even runs shorter than the one-second background poll. Multiple completions while the scope is still working coalesce into one alert when it is green; project and stream scopes are independent. The picker monitors while hidden, never switches focus, and does not replay old completions on picker startup or Pi reload. Closed/archived scopes and agents that disappear are not notification targets. Delivery failures do not interrupt agents or cause retry spam, and Do Not Disturb is respected. Explicit worklog-attention alerts are replaced, not sent in addition to completion alerts.

Agents add `brief` to a `project_worklog_append` event when a start, meaningful progress update, decision, blocker, or finish changes the picker-facing state. `brief.current` and optional `brief.next` are each limited to one plain-language sentence of at most 160 characters. `brief.attention` is `review` only for a deliverable awaiting review, `decision` for an explicit choice, `action` for a manual user step, and `none` while work is progressing or merely settled. Detailed evidence stays in `summary`, `result`, `reason`, `lesson`, or `blocker`. The newest event drives the card; live working activity temporarily takes status priority, and the next meaningful event clears or changes prior attention. Legacy events remain readable through deterministic compact fallbacks.

Projects can contain independently openable streams. Each stream receives its own literal Hyprland workspace (`Project · Stream`), inherited project instructions and skills, isolated notes, tasks, plans, local skills and artifacts, stream-scoped worklogs, and a separate Pi session directory. Git-backed streams also receive a shared stream-specific branch and worktree. Registration is immediate; the checkout is prepared on first open. Multi-repository projects require choosing the repository, while explicitly non-code streams can inherit the project directory. Preparation failures never fall back to a shared checkout. The recorded generated branch is the creation default, not the stream's identity: switching or renaming branches in an existing managed worktree does not block entry. Detached HEAD opens with a warning; opening never switches, resets, or renames your branch. The picker still verifies the managed directory and repository identity.

Broken stream records appear as named error rows beneath their project (and an error count on collapsed headers), without preventing healthy projects and streams from opening. Discovery quarantines invalid or ambiguous records without rewriting the registry; registry mutations remain strict, and unreadable stream scopes are retained during session reconciliation rather than silently forgotten. Explicit terminal/Pi attachment can resolve a healthy stream despite an unrelated broken sibling; ambiguous IDs or names remain blocked. Automatic terminal discovery also tolerates unrelated errors, but refuses attachment when the workspace could belong to a quarantined record (including an unreadable project's stream namespace).

The scope boundary and artifact model are defined in [`STREAMS-DESIGN.md`](STREAMS-DESIGN.md).

Only an explicit user request authorizes an agent to call `project_stream_archive`; completing the work does not. When asked to archive its attached stream, the agent writes its finish worklog and uses the archive tool as its final operation. Once the final response settles, a detached lifecycle process snapshots and closes the stream workspace—including the invoking Pi session—and marks the stream archived only after closure succeeds. Managed worktrees and branches are retained to avoid racing background writers and discarding data; cleanup is a separate future lifecycle. The parent project, sibling streams, artifacts, worklogs, and session history remain intact.

Web links are project-aware. In Kitty, a normal click opens or reuses a companion Vivaldi window beside the current project or stream terminal; Shift-click opens the link in the parent project's persistent `Project · Browser` workspace. `Super+B` toggles between the persistent project browser and the live project or stream workspace it was opened from, and falls back to the global `browser` workspace outside Project Object. Browser windows use the normal Vivaldi profile, while runtime window addresses are recorded only to route later links to the intended project window.

Last-scope closure now requires a verified native-session checkpoint before closing the project's Browser windows. The [guarded checkpoint bridge](BROWSER-RESTORATION.md) requires the configured Vivaldi adapter/companion extension, loaded on the browser's next normal restart; deployment never closes existing tabs. Saved windows can be restored in the same adapter instance, and already recovered windows can be adopted after restart. **Missing saved windows after a browser restart require explicit Restore saved windows / Cancel confirmation**, warning that late Vivaldi recovery could still create duplicates. Cancel leaves saved sessions untouched without an error notification. Automatic replay remains blocked until startup recovery can be proved complete. Unavailable bridges, ambiguous ownership, unsupported internal Workspaces and interrupted closes fail closed with the saved state retained.

Agents open web pages with `project-workspace-exec project-browser open URL [URL ...]`. This always creates one **app-style page window per URL beside the invoking agent**, without switching the user's workspace or taking focus, even if `--mode project` was supplied. It shares the normal Vivaldi process/profile and login state; it does not create per-workspace browser instances. Direct `project-browser open` calls with Pi's agent environment are routed through the same helper. Raw `project-workspace-exec vivaldi [--new-window] [--] URL [URL ...]` (also `vivaldi-stable` and absolute paths with those names) now delegates synchronously to the same packaged router, rather than using generic PID placement. Only HTTP(S) URL opens with plain DNS/IP hosts are supported (Unicode hosts/paths are normalized); other flags, profiles, app arguments, malformed ports/hosts, bare domains and non-web URLs are rejected before any browser launch. Keep launch diagnostics visible and wait for verification; do not background launches or guess a repair using the user's globally focused workspace. Agent-context `focus` requests are refused. Interactive Kitty links and `Super+B` retain their existing behavior and never reuse agent app windows.

A capability-bound, short-lived loopback redirect gives each app window a unique native app identity, including existing-browser handoffs. Before launching, a narrow named Hyprland rule matches only that identity and requests silent placement plus initial/activation-focus suppression. Launch success requires the specific new mapped window on the invoking workspace and delivery of the redirect, not successful loading/authentication at the destination website. URLs are HTTP(S)-only; the loopback endpoint checks the random path and exact Host, disables caching/referrers, logs neither paths nor targets, and closes after verification or a 15-second timeout. The reusable rule is disabled on exit; no per-launch rule list accumulates. Browser children do not retain Pi or launch context. Agent URL routing itself needs no debugger or extension; the native checkpoint bridge above is separate. App windows omit normal tabs/address bar; popups and later windows created by the site are not covered by the launch verification. A failed/timed-out launch may leave a window running. Non-Hyprland agent launches fail closed.

The hidden shared-browser regression is `tests/agent_browser_integration.py --hyprland /path/to/Hyprland --hyprctl /path/to/hyprctl --labwc /path/to/labwc --kitty /path/to/kitty --vivaldi /path/to/vivaldi [--helper /path/to/project-workspace-exec] [--router /path/to/project-browser]`. It uses a disposable profile, local test pages/cookies and private headless compositors/DBus, never the live desktop or account data. It checks cold/shared-process launches, a normal tabbed window in that process, same-workspace focus, wrapped/direct Pi calls, multiple URLs, raw Vivaldi URL and `--new-window` commands, and the reported backgrounded/output-discarding shell shape. Provider-style storage paths and query strings use local test pages, not real accounts. It checks initial-map workspace and transient focus via compositor events. PID and synthetic-cookie assertions establish process/session sharing, not a memory benchmark or real-account OAuth verification.

Agents launch other graphical applications with `project-workspace-exec COMMAND [ARG ...]`. It identifies the Hyprland workspace containing the invoking terminal from process ancestry, falls back to the exact workspace recorded by `project-terminal` (also when one terminal-server PID spans multiple workspaces), and refuses to guess from the globally active workspace. A silent one-shot Hyprland exec rule requests placement beside the agent, even if another workspace is focused. Dispatch success alone is not considered success: a unique inherited launch marker associates a newly mapped window with the launch, including through a waiting Python/shell parent when a sandboxed browser's own environment is unreadable. If necessary, the helper moves that specific window silently and rechecks its actual workspace before returning success. It verifies the first associated new window, not every future window an application might create. Correction happens after mapping, so this is not a guarantee against a transient appearance on the wrong workspace when native placement fails.

The helper waits up to 15 seconds for verified placement. On timeout or a placement error it returns nonzero; the application may still be running. Except for the capability-identified agent browser route above, existing-instance handoffs, environment-stripping applications without a marked ancestor, and applications that do not create a window cannot be verified, and unrelated windows are never moved as a guess. Use an application's fresh-instance option where needed; do not create per-workspace browser profiles as a workaround.

Steam has two deliberately narrow routing paths: exact `steam -silent` starts on `special:steam-hidden` and succeeds only after a newly tagged main client process is verified (a tray-only startup need not create a window); exact `steam steam://rungameid/APPID` verifies a new non-Steam-UI window through live process ancestry carrying that exact `SteamAppId` or `SteamGameId`, silently places that address on the invoking workspace, and rechecks it. A Steam-only named rule keeps delayed updater/login/settings windows hidden and suppresses activation; it does not match game classes. Its installation delegates to `steam-library` under the same lock as manual takeover. Explicit `project-workspace-exec steam-manual` opens verify existing-or-new client UI on the invoking workspace and release automated hiding/shutdown for that exact client lifetime; permanent class-wide hide rules are deliberately absent. Missing process identity, compositor errors and placement failures remain errors with no unrouted fallback. Other commands still require a new mapped window. See [`docs/steam-session.md`](../../../docs/steam-session.md) for the packaged Pegasus lifecycle worker. The opt-in `tests/steam_workspace_integration.py` uses private headless compositors/DBus and a compiled fake Steam process to test tray-only startup, delayed hidden UI and exact-game routing without touching real Steam, accounts or saves.

The same hidden-compositor harness accepts `--stream-lifecycle` to exercise source main/Editor entry, actual terminal focus/placement, missing-main exact-conversation recovery, missing panes, unsaved-Neovim refusal, paired close and reopening; `--keep-target-visible` adds a second virtual test output. This mode uses real Kitty/Neovim but a synthetic Pi acknowledgment process and preview stand-in, not real accounts, inference or Browser checkpoints. It still requires the executable arguments below; the Chromium argument is unused in lifecycle mode. Use the patched system Hyprland build when exercising native bounded window rules.

The opt-in real-browser regression is `tests/workspace_exec_integration.py --hyprland /path/to/Hyprland --hyprctl /path/to/hyprctl --labwc /path/to/labwc --kitty /path/to/kitty --chromium /path/to/chromium [--helper /path/to/project-workspace-exec]`. It requires an accessible DRM render node (default `/dev/dri/renderD128`), runs labwc headlessly with a GLES2 allocator, and nests Hyprland with a separate headless test output. All compositor sockets, profiles, and DBus activation are isolated; tests never use the live desktop or global input. It checks real invoking-Kitty ancestry against a stale recorded workspace, a different focused workspace, a wrapped Chromium launch, and recovery after deliberate removal of native launch tokens. The old helper fails the wrapped-browser target assertion under these conditions. Logs remain in the printed temporary directory.

Opt-in [Backlog.md records](../project-backlog/README.md) provide separate private scope-local stores and existing browser viewers. **Command Center is enabled project-wide**, including future streams. Newly created projects also get a ready PM store before publication, with a durable registry-owned `workingRecords: "backlog"` policy inherited by their streams; existing projects keep their current behavior. `project-backlog` routes operations independently of code worktrees; workspace entry does not open the issue tracker automatically. Open that scope's viewer explicitly with `project-backlog open` when needed. New enabled streams seed initial issues rather than a parallel TODO list. Registry-marked projects/streams do not create TODO.md, NOTES.md or plans/ scaffolding; worklogs and stable AGENTS.md scope remain. Their board is the existing connected view over the owning records, with lazy stable ports from one shared reservation registry and no per-project deployment. Existing opt-ins and port assignments are imported by an explicit approved migration, not maintained as per-project Nix lists. Stream `workingRecords` overrides (`backlog` or `none`) take precedence over project inheritance; the scoped `project-backlog policy` command updates that metadata without initializing stores. Existing records are migrated only through an explicitly approved cutover; legacy files are never automatically synchronized.

Inside a project or stream, `/catchup [optional focus]` gives the existing quick refresh. `/reenter [optional focus]` is separate: it rebuilds purpose, a small map of connected work, prior reasoning and the stopping point before offering one manageable first step. Re-entry is read-only orientation, not permission to resume work. See [warm re-entry](PROJECT-CONTEXT-INTEGRATION.md#warm-re-entry).

Inside a project or stream, `/init [optional goal]` performs a one-time low-ceremony setup of concise stable scope in `AGENTS.md`, immediate tasks in the selected store (scoped Backlog or legacy `TODO.md`), any essential operational guardrail, and a start worklog entry when one is not already present. Existing artifacts and worklog events are preserved and incorporated rather than blocking initialization. Only the completed initialization marker prevents another `/init`. Initialization never begins substantive work or external operations. PM-backed scopes preserve historical pointers when present but do not create new legacy task/note files. If a registry-marked project's PM helper is missing/unavailable, catch-up reports the gap rather than reverting to TODO bookkeeping.

Project Object-owned Pi skills live in `skills/<skill-name>/SKILL.md` under the project or stream home, alongside the other durable scope artifacts rather than in a repository. Project sessions load project skills; stream sessions load stream skills first and then inherit project skills. Supporting scripts, references, and assets stay inside the same skill directory. Run Pi's `/reload` after adding or changing a skill. Discovery accepts only direct `SKILL.md` files and singly linked regular supporting files in non-symlinked skill directories contained by the canonical private scope home. Pi loads a private, size-bounded runtime snapshot, while the Project Object directory remains the editable source of truth.

A read-only workspace snapshot can be captured without dispatching, focusing, moving, or closing windows:

```text
project-snapshot --project-id <project-uuid>
```

`project-snapshot --check-only` returns a strict JSON capture without replacing restoration data. `--remember` records conversations during navigation, including working agents, and preserves missing-pane conversations; it is **not** permission to close. Main/Editor navigation uses this to restore main chats after manual terminal closure. Close always performs separate strict activity/quiescence checks and preserves `snapshots/close-recovery.json` across partial failures/retries before committing the final restoration snapshot. Shared scope bookkeeping uses an independent merge lock, so concurrent operations cannot overwrite each other’s cached scope lists.

The normal snapshot command writes validated compositor metadata for the project’s live named workspace to `snapshots/workspace.json` inside the Project Object home. For every Project Object-managed Kitty window, the snapshot records each independently identified settled Pi session. Reopening a closed workspace launches every valid captured conversation in deterministic window order with `pi --session`; there is no fixed session-count limit. Closing is refused while any attached Pi agent is working. Unsupported or stale items are skipped and reported without preventing supported Pi sessions from reopening. Kitty geometry and tab/split topology, arbitrary applications, terminal scrollback, unsent editor text, and process memory are not restored yet; multiple sessions from one Kitty window therefore reopen as separate Kitty windows for now.

The hardened implementation also includes:

- strict registry and canonical UUID validation;
- derived, containment-checked XDG project and Pi-session paths;
- private `0700` directories and `0600` state files;
- rollback-aware project creation and workspace opening;
- bounded, error-handled Pi `AGENTS.md` injection;
- canonical, containment-checked project and stream Pi skill discovery;
- a private append-only project worklog with a validated Pi append tool, size-bounded recent-event injection at session start, and deeper on-demand `/catchup` retrieval;
- private, atomic, read-only capture of project workspace and window metadata;
- a Nix package and Home Manager module;
- isolated automated tests and a compositor-free demo harness.

Run the checks with:

```text
./scripts/test
./scripts/run-isolated-demo
```

Build the package directly with:

```text
nix-build --no-out-link -E 'with import <nixpkgs> {}; callPackage ./default.nix {}'
```

## Shared API connections (initial slice)

`project-api` stores one API definition per account in a private SQLite catalog at `$PROJECT_OBJECT_DATA_DIR/apis.sqlite` (normally `~/.local/share/project-object/apis.sqlite`). The credential is stored **once** in the desktop Secret Service via `secret-tool`; access rows enable that same connection globally or for selected projects. No API keys go in project repositories or the catalog.

```sh
project-api freeagent-login freeagent --client-id <client-id> \
  --redirect-uri http://127.0.0.1:8765/callback # prompts for app client secret; opens browser
project-api enable freeagent --project-id <project-uuid>
project-api enable freeagent --project-id <another-uuid> # same credential
# or: project-api enable freeagent --global
```

First register an app in the [FreeAgent Developer Dashboard](https://dev.freeagent.com/) and set its redirect URI **exactly** to `http://127.0.0.1:8765/callback` (choose another available port if needed). The login command binds only to loopback, validates OAuth state, exchanges the authorization code, and stores the app secret and rotating tokens in Secret Service. Tokens refresh automatically when needed. To use a test account, add `--sandbox` at login; sandbox and production are different connections. For a second project, run only `project-api enable freeagent --project-id <other-project-uuid>`—do not log in again.

In a Project Object terminal, agents can use `project-api list`, `project-api describe freeagent`, and `project-api request freeagent GET /v2/contacts` (add `--json '{...}'` for JSON writes). Only enabled APIs appear in these commands. Other APIs with static bearer tokens or header keys use `project-api add <id> --base-url https://... --auth bearer`, followed by `project-api credential <id>` and `project-api enable`. Existing CLIs like `gh` stay separate.

OAuth 2.0 authorization-code APIs can reuse `project-api oauth-login <id> --base-url https://api.example.com --authorize-url https://auth.example.com/authorize --token-url https://auth.example.com/token --client-id <id> --redirect-uri http://127.0.0.1:8765/callback` (see `--help` for scopes, PKCE, and client authentication choices). The reusable core handles browser authorization, state/PKCE, token storage, and refresh; FreeAgent only supplies its endpoint settings. Providers that do not issue refresh tokens or use other OAuth flows need separate support.

**Security boundary:** The catalog is private from other Unix users, not from processes running as the same user. An agent with unrestricted shell access can read the SQLite catalog or call Secret Service directly; this scoped CLI is a discoverability/convenience boundary, **not** enforced isolation against such an agent. Genuine project-to-project secret isolation requires process sandboxing or a separate trusted broker. Do not enable sensitive APIs for untrusted agents until that boundary exists.

## Planning documents

- [`ITERATION-ONE.md`](ITERATION-ONE.md) — intended first-iteration behavior and acceptance criteria
- [`PICKER-DESIGN.md`](PICKER-DESIGN.md) — minimum project object and current picker prototype
- [`PROJECT-CONTEXT-INTEGRATION.md`](PROJECT-CONTEXT-INTEGRATION.md) — XDG project homes, project-aware terminals, Pi injection, and demo evidence
- [`STREAMS-DESIGN.md`](STREAMS-DESIGN.md) — stream workspaces, artifacts, inheritance, summaries, and deliberate promotion
- [`HARDENING-REVIEW.md`](HARDENING-REVIEW.md) — resolved review findings, accepted workspace-name risk, and final verification
- [`INTERVIEW-RESPONSES.md`](INTERVIEW-RESPONSES.md) — broader product vision and requirements
- [`STATE-RESTORATION-CAPABILITIES.md`](STATE-RESTORATION-CAPABILITIES.md) — restoration capability audit
- [`RESTORATION-SPIKE.md`](RESTORATION-SPIKE.md) — isolated restoration experiments

## Questions

_To collect and discuss together._
