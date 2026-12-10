# Stream entry authoring

Entries are durable content folders; streams are work contexts. The project picker
is the entry point for both. **Super+E toggles the current stream ↔ its own Editor
companion workspace**, containing editor, stream-linked Pi and private live preview.
In the project picker select a stream and press **e** for entry authoring.
**Editor is stream-specific; Browser remains project-wide.** Super+B is unchanged.

```text
Project → Stream → agent sessions, guidance, tasks and history
             └─ works on Entry → MDX, optional local code/assets/data/private notes

┌─────────────────┬────────────────────┐
│ Neovim          │                    │
├─────────────────┤ Live Codex preview │
│ stream Pi       │                    │
└─────────────────┴────────────────────┘
```

## Explicit association

A linked stream opens its `Project · Stream · Editor` workspace with Super+E;
press again there to return to `Project · Stream`. If main has no windows, this
restores its captured Pi conversations (or a normal terminal when none are
available) and focuses the verified terminal. Entering Editor remembers current
conversations first, even during a working turn, so a later manual main-window
close does not require an earlier whole-stream close to be recoverable. Missing
pane conversations are retained individually; a live pane supersedes its own
older conversation. Reopening Editor reuses its panes.
For an unlinked stream the **existing
project picker** offers an explicit choice: create a new private draft or link an
existing entry. Merely opening/searching/cancelling this chooser does not write the
catalog or create an entry. Search, arrows/Ctrl+j/k, Enter and Escape work in the
chooser. Existing links cannot be silently replaced. Select a stream in the normal
project view and press **e** to inspect/open its linked entry or make that first
choice. Outside a stream, Super+E opens the normal project picker; select a stream
there first. The old read-only `codex-picker` executable is retained for
compatibility but is no longer a separate keyboard entry point.

The optional private catalog `streamEntries` map associates
`project-UUID/stream-UUID` with an existing stable page UUID. Projects other than
Arcane Codex can link entries too; the shared Codex host still renders them.
Entry identity is not a stream name, desktop workspace name, or window identity.
Multiple streams can explicitly link the same entry; this does **not** provide
isolated copies or a concurrent-editing lock. Archiving a stream does not delete
its entry. No automatic unlink, transfer, new project, nested stream or content
migration is introduced.

New drafts have empty MDX, the stream's initial title and deterministic IDs for
interrupted-registration recovery. They are private Draft notes with legacy
project kind, not invented prose, topics, collections or publication selection.
The new-draft action never adopts a matching title; existing-entry adoption is an
explicit chooser selection. Legacy explicit `--entry-only` retains its prior
exact-title adoption contract. Linking preserves source bytes and Ready/Draft
state. Registration uses a flock, atomic durable writes, exact catalog preimages
and observed-drift detection; coordinate unrelated catalog writers. A corrupt,
missing or deleted linked page fails closed, never gets replaced by a blank page.
Catalog edits invalidate existing pinned public selections; no policy hashes are
refreshed automatically and nothing is published.

Canonical content remains outside Git at
`~/matrix/data/arcane-codex-notion/mdx-authoring/pages/<directory>/`. This change
does not convert legacy pages to registered code-owning entry folders or move
notes/assets. Registered workspace code and private-folder exclusion are owned by
the Codex host's `workspace/docs/entry-workspaces.md` contract.

## Agent integration

New agents use **project-terminal --project-id … --stream-id …**, not a separate
editor-agent path. Their working directory is the entry folder, while their
project/stream identity and Pi session storage remain the normal stream's.
Consequently normal stream guidance/history, working/ready indicators, Waybar
counts and Super+N attention navigation apply. A new entry is not a new chat scope.
Only verified agents **already in that Editor companion** are reused. Ordinary
main-workspace agents are left untouched, even if earlier authoring reused one.
When adopting the former same-workspace layout, move only recorded, identity-verified
authoring editor/preview windows and explicitly authoring-owned agents; do not move
ordinary stream agents or unknown, grouped, fullscreen or manually relocated panes.
The Editor's own agent can therefore coexist with a main-workspace agent under the
same stream identity.

Reuse checks live process start times and project/stream/Kitty activity records.
Prefer the active or previously selected verified stream terminal, then its most
recent valid agent. An authoring-class window without a verified activity record
causes a retry diagnostic rather than adoption or a duplicate Pi. Ambiguous shared
Kitty-server ownership is not guessed. Super+N retains existing ready/waiting
semantics; working agents show status but do not become ready targets prematurely.
Both main and Editor count as locations of one stream, including when only the
Editor remains live. **Navigation treats them as independent stops.** Super+N
chooses the newest ready workspace elsewhere; Shift+Super+N reverse-cycles ready
workspaces. A workspace is ready when it has an idle agent and no worker **there**:
a working main agent does not block a ready Editor, or vice versa. Multiple idle
agents sharing one workspace produce one stop; a worker in that same workspace
keeps it ineligible. Visits do not consume waiting state.

Destinations use actual unique mapped Kitty PID/start-time proof. An unproved,
moved or ambiguous agent cannot invent a stop; a live worker with unknown location
conservatively blocks that scope's readiness until disambiguated. Legacy records
without Kitty metadata remain main-only. Completion ordering uses completedRun,
not heartbeat updates, and excludes the current workspace rather than its entire
stream. **Stream dots, Waybar counts and settled notifications remain aggregated
as before**, including the no-workers-in-scope green rule; navigation can therefore
reach a ready Editor while the owning stream still shows another working agent.

## Placement and runtime ownership

Hotkeys capture the current stream workspace once, independently of inherited
agent environment. Explicit agent handoffs require verified invoking-terminal
ancestry:

```sh
arcane-authoring --project PROJECT_UUID --stream STREAM_UUID --no-focus
```

The project picker can deliberately enter a selected stream and hand off with
`--from-picker`; the launcher verifies its parent against this generation's
picker daemon and checks the origin is the selected stream's main/Editor workspace
before reading or binding content. Explicit terminal handoffs prove the same
paired scope through real invoking ancestry. After proof the operation detaches
from that ancestry, so its frozen Editor target cannot be overridden by a main
terminal or a subsequently reopened picker. No-focus agent handoffs launch there
silently; user shortcuts switch there explicitly. Registered workspace-role
collisions or an unowned pre-existing Editor workspace fail closed. Apart from
the verified migration described above, moved authoring windows cause a diagnostic,
not relocation. Other windows are not resized, hidden or closed. The three
owned panes get exact floating geometry; grouped/fullscreen/moved panes fail
explicitly. Reopen reapplies the layout and recreates only missing panes. A normal
shortcut focuses Neovim only while Editor remains active; agent handoffs use
`--no-focus`. Super+E can return to main while preview startup is pending and
reenter the same starting Editor without spawning another operation.

Stream snapshots include both locations and preserve each window's workspace and
Pi session identity. Working-agent and quiescence checks cover both. Stream close
and archive confirmation include both locations; authoring startup and closure
share a lock, with normal registered main entry coordinated by that same lock.
A monotonic close marker in that same lock inode invalidates older pre-lock
requests across an ordinary close, even though the stream remains registered.
The picker’s normal main entry uses that same coordinated restoration path,
including when Editor is the only surviving location. Delayed picker opens
revalidate registration, close generation and user focus after preparation;
terminal startup is verified rather than inferred from a spawned launcher.
Session bookkeeping merges individual scope updates under a shared file lock.

**Super+X from Editor closes the whole stream: main and Editor.** A close checks
all panes and agent activity before touching the shared project Browser. Starting
or unverified Pi agents are not treated as idle. Known Editor buffers must be
verified saved through their own Neovim socket; Neovim is asked to `qall` without
forcing, rather than killing its terminal. A moved window or changed process
identity is left untouched. Partial failures retain a separate close-recovery
checkpoint across retries, including conversations in panes that already exited.
The error identifies surviving panes instead of claiming an atomic rollback.
Close landing excludes both paired locations; empty registered main workspaces
can be reopened safely. Project Browser checkpoint safeguards remain in place.

Main restoration does not pull Editor sessions onto main; Super+E resumes the
single retained authoring-owned Editor session when it is not already live.
Multiple retained Editor sessions require explicit selection rather than a guess.
Entry files, session history, managed Git branches/worktrees and project-wide
browser semantics remain unchanged.

The immutable launcher uses a valid stream Codex development checkout, otherwise
the canonical Codex checkout. This intentional development-only checkout
dependency permits hot reload; it is not mutable system configuration. The host
and shared dependencies are not copied into every entry. Missing dependencies may
be installed once from the existing lockfile; incomplete existing trees are never
deleted/replaced. Each stream has an on-demand
`arcane-authoring-preview@STREAM_UUID.service`, distinct Next output and a stable
loopback port in 44100–44299. Service specs record non-Codex owning project IDs;
existing Codex service specs remain compatible. Another process's port/server is
never adopted or restarted. Logs:
`journalctl --user -u arcane-authoring-preview@STREAM_UUID.service`.

Locks/window records live under `$XDG_RUNTIME_DIR/arcane-authoring/`; port state
under `~/.local/state/arcane-authoring/`. Shared-profile preview launches use the
existing verified no-focus browser router. No authenticated tabs/profile storage
are inspected or closed. Preview remains private development output, not a public
build or release input.

## Verification

The authoring Nix check runs private entry creation, concurrency/recovery,
read-only choice discovery, explicit same-title creation, binding preservation,
privacy/identity failures, multi-project scope resolution, workspace handoff,
three-pane geometry, PID/window refusal and repeated/missing-pane/new-agent reuse
regressions. The old read-only picker has its own retained projection/navigation
tests. Project Object tests cover picker requests, stream terminal environment,
working/ready counts and attention navigation. The native chooser probe runs only
inside `private-x11-run` on synthetic data; no live desktop input or new display
server in the host namespaces is needed.
