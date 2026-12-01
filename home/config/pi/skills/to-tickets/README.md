# Scoped planning with Matt Pocock's skills

The managed set is `/grill-me` → `/to-spec` → optional `/to-tickets`. All three are explicit-only; use `/skill:<name>` for the native skill command. Small work can skip a spec or a ticket breakdown. Existing `/to-spec` behavior (a concise Document and a few issues) is preserved; `/to-tickets` reuses those issues rather than making a second backlog.

`to-tickets` is adapted from Matt Pocock's MIT-licensed [skill at fe3b143d813e0d9f0b22531e4e4c5f239745d643](https://github.com/mattpocock/skills/blob/fe3b143d813e0d9f0b22531e4e4c5f239745d643/skills/engineering/to-tickets/SKILL.md). Copyright and license are retained in `LICENSE`. The existing grill-me and to-spec adaptations retain their own pinned provenance. Updates are reviewed source changes through Home Manager, not mutable installers or automatic upstream updates.

## Integration contract

- `project-backlog enabled` must succeed before record commands; opted-out/unavailable scopes receive an unsaved conversational draft. Do not initialize a tracker, open viewers or change the attached scope.
- Project and stream ownership comes from Project Object, independently of the repository. A stream label is not an ownership selector. Only the attached owner's records can be changed.
- Specs and developed thinking are Documents; intended work is Issues; uncommitted ideas remain Drafts. Native Documentation/References and document backlinks connect these records without copies. Repository-owned technical documentation and existing evidence remain at their authoritative paths and can be linked, not migrated into the store.
- Publish an approved breakdown as small end-to-end outcomes. New tickets are unassigned To Do work, never automatic dispatch. Acceptance criteria must test new behavior. Same-store issue parents and dependencies use native fields; external context uses qualified owner/record links with explicit semantics, never foreign bare IDs in native fields.
- Reuse existing work, preserve unrelated fields, verify saved results and recover from partial publication by inspecting records before retrying. Agents maintain records; there is no additional administration job for Sumeet.

The upstream setup skill is not installed: its per-repository tracker configuration would misrepresent private project/stream ownership. The upstream `grill-with-docs` wrapper calls a harness-specific Skill tool and writes glossary/ADR files by default; the existing adapted `grill-me` already captures scoped discovery without imposing those writes. Existing terminology, ADRs and repository documentation remain authoritative. No auto-invoked implementation, triage fleet, parallel orchestration or upstream `ready-for-agent` execution signal is added.

This is a workflow integration, **not** a shipped project-wide board or document index. The source-backed UI evaluation belongs to Connected Boards / doc-2, linked from its scoped TASK-3/TASK-4; Surface / TASK-5 retains connected-view implementation ownership. Atlas has useful existing multi-store UI but is not adopted, installed or launched here.

## Verification

```sh
PI_TICKETS_CORE=/path/to/pi-monorepo/dist/core node --test tests/pi-to-tickets.test.mjs
PI_TICKETS_SDK=/path/to/pi-monorepo/dist/index.js PI_TICKETS_LIVE=1 node --test tests/pi-to-tickets-live.test.mjs
```

The loader test uses actual Pi skill/template loaders and can select deployed resources with `PI_TICKETS_AGENT_DIR`. The opt-in model test uses constrained CLI operations in disposable private stores, not real project records or a GUI. It checks the approval gate, issue reuse, native links, qualified foreign context, repeat publication, unrelated-record preservation and unavailable/wrong-scope fallback. Retained artifacts are printed under the existing evaluation cache. Model tests provide bounded behavioral evidence, not a guarantee for every future model/conversation. Existing spec tests remain relevant; `enabled` is included in their constrained test tool.
