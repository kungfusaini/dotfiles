# Scope-local Backlog.md pilot

Backlog.md supplies the existing CLI and viewer; this bridge only connects them to Project Object scopes. The opt-in list is `programs.project-object.backlog.scopes`. Initially only **Command Center · Agents** is enabled.

## Use

In an attached pilot terminal, `project-backlog` forwards normal Backlog.md arguments to the attached scope's private store, regardless of source checkout. For example:

```sh
project-backlog task list --plain
project-backlog task create 'A useful outcome' --ac 'Observable result'
project-backlog task edit TASK-1 -s 'In Progress'
project-backlog open
project-backlog where
```

`/catchup` checks the pilot with the read-only `project-backlog enabled` probe (exit 0 enabled, 1 opted out, 2 unavailable). In enabled scopes it asks the agent to inspect issues and bounded draft/document listings, opening document bodies only when relevant. Drafts remain ideas, not committed tasks; legacy TODO/NOTES are consulted as relevant rather than synchronized. The probe creates no store or service, and catchup does not change records. Unconfigured scopes keep their existing catchup flow; probe/access failures are reported as visibility gaps rather than an empty backlog.

Records live under the owning scope's `issues/backlog/`, outside code repositories and isolated worktrees. Initialization is filesystem-only: no Git repository, auto-commits, remote operations, or generated agent instructions. The helper rejects absent, archived, ambiguous and unconfigured scopes rather than selecting another store. Local files are private; the live viewer is editable and loopback access is not a security boundary against other local processes.

On first entry to an enabled closed workspace, the picker opens its viewer. A user-service worker removes terminal-ancestry ambiguity before calling the existing verified `project-workspace-exec project-browser` route. An existing correctly titled app window on that exact workspace is retained without moving or focusing it. Manually closing the viewer does not change tasks; `project-backlog open` opens it again. A viewer failure warns without rolling back the workspace.

The server starts on demand, remains available while the graphical session runs, and stops with that session. Closing a workspace closes its viewer through the existing workspace lifecycle, not the shared browser process. No browser/profile restart is part of this feature. Service logs are in the user journal under `project-backlog-<scope UUID>` and `project-backlog-viewer-<scope UUID>`.

## Minimal agent guidance

Use `project-backlog` for new multi-step work in the pilot. Keep records useful to the next agent: intended outcome, a few acceptance criteria, important blockers and verified results. Maintain them yourself; Sumeet should not administer tickets. Read individual command help when needed. Existing `TODO.md` remains legacy work to consult; do not bulk-migrate or maintain duplicate tasks. Deprecating it is a future goal, not this rollout. No mandatory interview/spec/ticket ceremony is introduced.

## Verification

```sh
BACKLOG_TEST_BINARY=/path/to/backlog python -m unittest discover \
  -s home/packages/project-backlog -p 'test_*.py' -v
```

Tests use disposable registries/stores and mocked launch boundaries. The real CLI test verifies one store from unrelated checkouts without changing their files. Picker tests cover first-entry-only launch and non-fatal failures. The upstream viewer's browser/CLI live updates, contention, dependency readiness and restart persistence were separately exercised in an isolated trial at the pinned revision.

The pilot intentionally does not migrate existing tasks, replace the picker briefing/worklog, create a custom viewer, install Matt Pocock's orchestration suite, or grant agents new implementation authority.
