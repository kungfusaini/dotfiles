---
name: to-tickets
description: "Break an agreed spec, plan or conversation into approved, independently verifiable tickets in the attached scope's Backlog. Explicit /to-tickets or /skill:to-tickets; never starts implementation."
disable-model-invocation: true
license: MIT
---

Turn settled work into a small set of **vertical slices**: each ticket delivers a narrow, complete, independently verifiable outcome, not just one implementation layer. Adapted from Matt Pocock; see README.md for pinned provenance.

## Establish context and ownership

Use the existing conversation or the supplied spec reference. Read a referenced spec fully, using bounded continuation if necessary. Do not require a spec when the conversation already suffices, another interview, or upstream tracker setup. Keep decisions, proposals and unknowns distinct. Investigate facts read-only; do not invent requirements. Small work may need just one ticket. Preserve the larger goal separately from the next milestone.

Use only `project-backlog` for persistence, never raw `backlog`, GitHub or `.scratch/`. The attached project/stream owns new records; the repository checkout, a stream tag, a URL port and Backlog's `project` field do not select an owning store. Do not change scope environment variables to reach another store. If the requested destination is elsewhere, explain the mismatch and return a conversational proposal, not records in a substitute scope.

First run the read-only `project-backlog enabled` probe. Only exit 0 permits record access. Exit 1 means not opted in; exit 2 is an unavailable/invalid scope or store, not an empty backlog. If the helper is missing or the probe fails, return an unsaved breakdown and explain the visibility gap. Do not initialize stores, start viewers, allocate ports or fall back to repository files or another tracker.

In an enabled, appropriate scope, list tasks and documents (`task list --plain`, `doc list --plain`), then read relevant records. Reuse matching tickets, including any already created by `/to-spec`; compare their actual contents, not only titles. Do not reopen completed work without an explicit request. Relevant Drafts remain uncommitted until the user approves intended work. Use CLI help for real options and returned IDs/paths, never guessed ones.

## Propose before publishing

Present a short numbered breakdown with, for each slice:

- **Outcome/demo:** what changes for the user and how to verify it.
- **Acceptance:** a few observable criteria that can fail before the work is done and are satisfied by this slice, not another ticket.
- **Blocked by:** only genuine prerequisites, distinguishing existing tickets from proposed ones.
- **Owner/context:** attached owner, source spec and any relevant parent/foreign context.

Prefer independently demonstrable slices over schema/API/UI-only tickets. Include prefactoring only when it genuinely enables the outcome. For a wide mechanical refactor that cannot land as green vertical slices, propose expand → migrate → contract, preserving working intermediate states; shared integration branches require a separate approved execution plan.

Ask for approval of the breakdown before record writes. Do not turn approval to explore or make a proposal into approval to publish. If this exact breakdown was already approved, do not ask again. Allow merging/splitting; don't manufacture dozens of tickets or force a ceremony for a tiny change.

## Publish the approved work

Check approval covers local record changes. Saving tickets never authorizes implementation, dispatch, a branch, deployment or external publication. Inspect current records again before writing if context changed. Create/reuse blockers first; use actual returned IDs. New tickets stay **To Do**, with `--assignee ""`, unchecked acceptance criteria and no active plan/implementation notes. If that status is not configured, stop and explain rather than changing configuration or guessing a mapping. Do not apply `ready-for-agent` as an execution signal.

Use `task create <title> --status 'To Do' --assignee '' --ac <criterion> --doc <source>` as appropriate. Specs remain **Documents**, not duplicate spec issues. Omit `--doc` only when there is no source document. Every ticket should have meaningful Documentation/References to its source and related context; update an owned source spec with backlinks to the resulting tickets, preserving unrelated content.

Keep these relationships separate:

- **Ownership:** determined by the attached scope, not a label.
- **Breakdown:** `--parent <id>` only for an explicit existing **same-store** parent issue; a Document is not a native task parent.
- **Prerequisites:** `--depends-on <ids>` only for genuine same-store blockers. Never infer blockers from ordering alone.
- **Cross-scope context:** qualified owner + record + verified URL/reference, with the relationship explained. Never put a foreign bare ID in native parent/dependency fields, infer parenthood from References, rewrite another owner's records, or claim a local readiness flag covers foreign blockers. Missing, archived or unresolved targets remain visibly unresolved; do not retarget them.

Use additive edits (`--add-doc`, `--add-ref`) on reused tickets. Read existing dependencies before editing them: `--depends-on` replaces the list, so preserve unrelated prerequisites. Do not rewrite existing acceptance/status/ownership, close a parent, delete superseded tickets, migrate legacy TODOs or mutate other owners as incidental cleanup.

Verify saved records through the CLI: owner, status, criteria, source links, parent and prerequisites. On partial failure, report exactly what was saved and what is missing; inspect and reuse those records on retry instead of creating duplicates. Update the owned source's backlinks with verified results, not guessed IDs. Finish with qualified record references and remaining uncertainty. The agent maintains records; Sumeet should not have to administer tickets.

This skill prepares records, not the connected-board UI. Project-wide aggregation and downstream documentation views are separate capabilities; do not claim that links alone implement them.
