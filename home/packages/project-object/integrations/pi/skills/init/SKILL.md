---
name: init
description: Initialize a newly created Project Object project's or stream's minimal durable artifacts from the user's stated goal and current conversation. Use only when explicitly directed by the Project Object /init command.
disable-model-invocation: true
---

# Initialize a Project Object scope

This is a one-time, low-ceremony orientation pass for the attached project or stream. It establishes enough durable state to resume the scope later. It does not begin substantive work.

## Preconditions

1. Require `PROJECT_OBJECT_ID` and `PROJECT_OBJECT_HOME`. When `PROJECT_OBJECT_STREAM_ID` is present, also require `PROJECT_OBJECT_STREAM_HOME`.
2. Resolve paths relative to this skill directory.
3. Treat existing scope artifacts and worklog entries as context to preserve, not as a reason to refuse initialization.

## Determine the goal

Use the user's `/init` arguments and the active conversation as evidence. Read existing inherited instructions and immediately relevant repository documentation only when needed to avoid inventing facts.

If the attached scope's goal is still genuinely unclear, ask at most one concise clarifying question and make no changes yet. Otherwise initialize directly without presenting a lengthy questionnaire or draft ceremony.

## Write the minimum useful state

Modify artifacts owned by the attached scope only. For a stream, never edit project-level artifacts during initialization.

### `AGENTS.md`

When present, replace the `<!-- project-object:init-scope -->` placeholder with a concise objective, initial boundary, authoritative source, and any stable constraints or safety rules future agents must always receive. If the placeholder is already absent, preserve the existing guidance and make only the smallest addition needed to capture the stated goal. Keep it short because this file is injected into every attached session. Do not add temporary status, mutable figures, task detail, or a transcript summary.

Separate known facts from hypotheses. Do not claim that exploratory assumptions are established architecture, and never erase existing guidance merely to normalize the file.

### Working records

Check the attached scope's policy with `project-backlog configured`. Exit 0 selects Backlog even if its store is not initialized yet; exit 1 keeps the legacy layout below only when scoped guidance does not select Backlog. A conflict between guidance and helper policy is an access gap, not permission to create a parallel task list. If the helper is absent and scoped guidance does not select Backlog, use the legacy layout. For other helper failures, or when scoped guidance selects Backlog but the helper is missing, stop and report the access gap rather than creating a parallel TODO list.

For Backlog scopes, use the scoped wrapper to read existing issues and relevant documents. `/init` authorizes the minimal local records setup, not a viewer or service launch. New PM-backed projects already have an initialized owning store from workspace creation; their streams inherit it without a per-project deployment. Reuse initial tasks already seeded by stream creation; add only missing immediate, scope-owned actions, with no task quota. Keep ideas in Drafts and developed notes/plans in Documents. Do not promote an idea to intended work automatically. Do not create `TODO.md`, `NOTES.md` or a parallel `plans/` workflow for PM-backed scopes when those artifacts are absent. Preserve existing task-free pointers, historical files and research/prototype paths intact; do not create new working plans in legacy files.

For legacy scopes, use the existing `TODO.md` `Now`, `Next`, and `Waiting` sections. Preserve existing tasks and merge roughly three to seven immediate, scope-owned actions without duplication. Prefer discovery and decision steps before implementation when the goal is exploratory. Put real external blockers under `Waiting`; do not duplicate completed history. Leave `NOTES.md` and `plans/` untouched unless the user already supplied rough material or an actual detailed plan worth retaining; do not create a plan merely because the directory exists.

Create or change a Project Object-owned skill only when the user separately requests that reusable workflow.

### Worklog

Ensure the worklog records why the attached scope exists and its first next action. Reuse an existing accurate `start` entry rather than duplicating it; otherwise append one with `project_worklog_append`. Do not fabricate historical events. For a stream, do not set `projectAttention` during initialization unless the user explicitly identified an immediate parent-project concern.

## Finish atomically

After all intended artifact edits and the start worklog succeed, run:

```bash
python3 scripts/mark.py
```

This safely records that one-time initialization completed; it does not inspect or reject existing scope content. If marking fails, report it and stop. Never retry by overwriting artifacts.

Reply with only:

- the scope objective in one sentence;
- files changed;
- the first next action and any real blocker (use saved issue references for Backlog scopes).

## Hard boundaries

- Do not SSH, call external services, modify repositories, run deployments, or begin implementation.
- Do not copy credentials, tokens, private keys, secret values, or sensitive command output into artifacts or worklogs.
- For stream initialization, do not edit project-level artifacts or automatically promote stream information.
- Do not rerun initialization after the one-time initialization marker has been written.
- Preserve and merge existing scope content; never erase it merely because it predates `/init`.
