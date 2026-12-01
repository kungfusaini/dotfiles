---
name: to-spec
description: "Turn the current conversation into a concise local spec and a few linked, agent-maintained issues. Synthesize existing understanding; do not interview again or implement."
disable-model-invocation: true
license: MIT
---

Synthesize what the conversation already established. Do not start another interview or require upstream tracker setup. This command prepares records, not code: saving a spec or issues does not authorize implementation. Follow normal approval and privacy boundaries.

## Capture the understanding

Use existing project vocabulary and relevant repository facts. Inspect missing facts read-only when needed, without turning synthesis into a new research project. Do not ask the user to choose testing seams or repeat decisions already discussed.

Write a short spec with only the sections that help:

- **Goal:** the intended outcome and why it matters.
- **Agreed scope:** requirements and constraints actually accepted, separate from suggestions.
- **Acceptance:** a few observable outcomes and how to check them; mark unconfirmed testing approaches as proposals.
- **Open questions and deferred work:** unresolved choices, assumptions, experiments needed, and what is outside this milestone.

Keep the larger vision distinct from the next milestone. Preserve consequential details, negative requirements and explicit deferrals; do not turn uncertainty into a decision. Use a source conversation reference when available, not a transcript dump. No exhaustive user-story list or mandatory architecture template.

## Save in the attached scope

Use `project-backlog`, not raw `backlog`, to keep records in the attached project's or stream's private store. First run the read-only `project-backlog enabled` probe. Only exit 0 permits record access; exit 1 means not opted in and exit 2 means unavailable/invalid, not an empty backlog. On failure or a missing helper, return an unsaved conversational draft and explain the gap without trying record commands that might initialize a store. Likewise, do not save another project's or stream's work into this scope as a substitute. Do not enable a tracker, change scope environment variables, start viewers, or fall back to repository files or an external service.

After a successful probe, check existing tasks and documents before creating anything:

```sh
project-backlog task list --plain
project-backlog doc list --plain
```

For an enabled, appropriate scope, use command help as needed. Create a specification document with `project-backlog doc create "Title" --type specification`, then save its body with `project-backlog doc update <doc-id> --content <markdown>`. Reuse a matching existing spec instead of creating a duplicate; read it before updating and preserve unrelated content. Use actual CLI-returned IDs and paths, never guessed ones.

## Leave useful work for agents

Create only the few issues the agreed scope supports. Each should describe a small, independently verifiable outcome with a few acceptance criteria. Link each issue to the saved spec using `--doc <saved-document-path>`. Add dependencies only where one outcome genuinely blocks another, using returned issue IDs. Keep new issues in **To Do**, explicitly using `--assignee ""` to avoid a configured default assignee; do not assign, start, or implement them.

If the work is not yet buildable, say so. Keep unknowns in the spec; a bounded investigation or prototype may be the next issue instead of speculative implementation tickets. Do not invent tasks just to fill a list. Reuse relevant existing issues rather than duplicating them, and do not rewrite unrelated tasks or migrate `TODO.md`.

Keep ownership, decomposition and prerequisites separate. Native parent/dependency fields accept only same-store issues, never a Document or a foreign bare ID. Link relevant project/stream context with qualified owner + record references and meaningful Documentation/References; do not infer a parent or prerequisite from a context link or rewrite another owner's records. Use additive links when updating existing issues, preserving unrelated prerequisites and content. Missing or archived context stays visibly unresolved.

Record the resulting issue IDs in the spec. Confirm the saved records through the CLI. If a write fails, report what was actually saved and what remains; inspect before retrying to avoid duplicates.

End with a brief summary of the saved spec and issues, or the unsaved draft. For a deliberate multi-ticket breakdown, offer `/to-tickets` as an optional next step; it reuses these issues and asks approval of its breakdown before publishing changes. Do not run it automatically. No additional grilling, automatic implementation, or requirement that Sumeet administer the tickets. Linked records are groundwork, not a claim that connected project/stream views already exist.
