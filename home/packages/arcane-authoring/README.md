# Stream entry authoring

Entries are durable content folders; streams are work contexts. The project picker
is the entry point for both. **Super+E** opens/reuses the current stream's editor,
stream-linked Pi agent and private live preview. In the project picker select a
stream and press **e** for entry authoring. Super+B remains unchanged.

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

A linked stream opens directly with Super+E. For an unlinked stream the **existing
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
Existing verified stream agents are reused without changing their working
directory, session or instructions. An agent working on legacy application code
may therefore still be in its stream checkout; reopening authoring does not
silently reset that session.

Reuse checks live process start times and project/stream/Kitty activity records.
Prefer the active or previously selected verified stream terminal, then its most
recent valid agent. An authoring-class window without a verified activity record
causes a retry diagnostic rather than adoption or a duplicate Pi. Ambiguous shared
Kitty-server ownership is not guessed. Super+N retains existing ready/waiting
semantics; working agents show status but do not become ready targets prematurely.

## Placement and runtime ownership

Hotkeys capture the current stream workspace once, independently of inherited
agent environment. Explicit agent handoffs require verified invoking-terminal
ancestry:

```sh
arcane-authoring --project PROJECT_UUID --stream STREAM_UUID --no-focus
```

The project picker can deliberately enter a selected stream and hand off with
`--from-picker`; the launcher verifies its parent against this generation's
picker daemon and checks the target is the current workspace before reading or
binding content. It then detaches that authoring operation from the GUI's process
ancestry, so reopening the picker elsewhere during preview startup cannot retarget
later window launches. It does not move an existing authoring window from
another workspace. Other windows are not resized, hidden or closed. The three
owned panes get exact floating geometry; grouped/fullscreen/moved panes fail
explicitly. Reopen reapplies the layout and recreates only missing panes. A normal
shortcut focuses Neovim only while the original workspace remains active; agent
handoffs use `--no-focus`.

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
