# Scope-local Backlog.md records

Backlog.md supplies the existing CLI and viewer; this bridge connects them to Project Object scopes. `programs.project-object.backlog.projects` opts in a parent and all its current/future streams. `backlog.scopes` retains exact opt-ins and stable overrides. **Command Center is enabled project-wide; other projects are unchanged.** Each scope has its own private store and viewer, not a shared cross-stream board.

## Use

In an attached enabled terminal, `project-backlog` forwards normal Backlog.md arguments to that scope's store, independently of code checkouts:

```sh
project-backlog task list --plain
project-backlog task create 'A useful outcome' --ac 'Observable result'
project-backlog task edit TASK-1 -s 'In Progress'
project-backlog open
project-backlog where
```

Two read-only probes serve different purposes. `configured` checks policy (0 opted in, 1 opted out, 2 error), including a newly allocated stream UUID before registration. It is not a readiness or registry-validity check. `enabled` additionally validates the active scope and initialized store (0 ready, 1 opted out, 2 unavailable). Neither creates records, assigns ports or starts services. `/catchup` uses only `enabled`, reads issues and bounded draft/document listings, and opens document bodies selectively. Failures are visibility gaps, not an empty backlog or permission to fall back to a parallel task list.

Records live under the owning scope's `issues/backlog/`, outside repositories/worktrees. Initialization is filesystem-only: no Git repository, auto-commits, remote operations or generated agent instructions. Actual record access rejects absent, archived, ambiguous, foreign and unsafe scopes rather than selecting another store. Local files are private; the viewer is editable and loopback access is not a security boundary against other local processes.

## Project inheritance and viewers

Project policies reserve a non-overlapping inclusive port range. On explicit viewer/server use, a locked `.backlog-ports.json` in the project home assigns a stable port to the scope UUID; reservations survive restart/archive and are never silently reassigned. Corrupt/unsafe/exhausted maps fail closed. Keep this runtime map when restoring, and do not change ranges or reuse reservations behind running servers. Explicit scope overrides use their original port/unit names; Command Center · Agents retains port 16420.

Use standard [systemd instance templates](https://www.freedesktop.org/software/systemd/man/latest/systemd.unit.html) (`project-backlog@UUID` and `project-backlog-viewer@UUID`) for inherited scopes, avoiding a deployment per stream. On first workspace entry, the viewer worker uses the existing verified `project-workspace-exec project-browser` route. An existing matching app window on that exact workspace is retained without moving or focusing it. `project-backlog open` reopens a manually closed viewer. Launch failure warns without rolling back the workspace; no shared browser/profile restart is involved.

Servers start on demand and stop with the graphical session. Closing a workspace closes its viewer through the existing lifecycle, not the shared browser process. Journals use those instance names, or the established `project-backlog-UUID`/`project-backlog-viewer-UUID` names for explicit scopes. The upstream [filesystem-only CLI and browser](https://github.com/MrLesk/Backlog.md) remain the tracker; no custom UI/proxy is introduced.

## Agent-owned working records

Drafts are uncommitted ideas; Documents are developed thinking/specs/plans; Issues are intended work. Agents consult relevant records and maintain status, blockers and verified results. Saving is not implementation authorization. No mandatory interview/spec/ticket ceremony is introduced.

New streams inherit policy, get task-free legacy pointers, and seed initial issues in private unpublished staging. The internal `prepare-stream` command accepts only an opted-in unregistered UUID and its canonical owned `.UUID.creating-PID-TIME` directory; ordinary discovery/open/record routes cannot reach it. The registry is published only after records are ready, and that publication is the commit point: a complete visible scope is never deleted on late cancellation. Pre-commit failure discards only unpublished setup; uncertain publication retains files for recovery. Pi waits asynchronously for setup (ten-minute soft deadline); cancellation sends SIGTERM and awaits cleanup of the owned initializer group, including descendants. No viewer, worktree activation or implementation starts. `/init` reuses seeded issues, and unconfigured scopes keep the legacy layout.

The Command Center cutover is a separately approved one-time records migration, not automatic importer behavior. Exact legacy originals remain historical; current work is not synchronized back to them. Existing research, prototype code, media and evidence keep their referenced paths; Documents can link these without duplicating generated assets or claiming unfinished research is complete. Picker briefings/worklogs and repository-owned documentation retain their roles.

## Verification

```sh
BACKLOG_TEST_BINARY=/path/to/backlog python -m unittest discover \
  -s home/packages/project-backlog -p 'test_*.py' -v
```

Tests use disposable registries/stores and mocked graphical boundaries. They cover policy/readiness, parent/future/foreign/archived scopes, concurrent stable allocation, corrupt maps, real CLI/server behavior, scope isolation and exact viewer routing. Picker integration tests verify real future Git/non-code issue seeding, task-free pointers and rollback. Extension regressions exceed the former five-second deadline and cancel during seeding, verifying a responsive caller, no premature discovery/open/write, unpublished cleanup and no delayed descendant write. Broader viewer live updates and persistence were separately tested at the pinned upstream revision. The opt-in `tests/pi-project-backlog-init.test.mjs` runs real-model initialization against an arbitrary project policy in private fixture data (`PI_PROJECT_INIT_LIVE=1`, `PI_PROJECT_INIT_SDK=/path/to/dist/index.js`, `BACKLOG_TEST_BINARY=/path/to/backlog`); model-visible exit codes and restricted tools verify seeded-issue reuse, parent/pointer preservation and no substantive work. No test creates a production stream or resumes migrated work.
