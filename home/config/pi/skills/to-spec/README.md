# to-spec for Command Center

Adapted from Matt Pocock's MIT-licensed [to-spec skill](https://github.com/mattpocock/skills/blob/bbadaa631c37af594e5a05c9cefacd9956136b18/skills/engineering/to-spec/SKILL.md). The original license is retained in `LICENSE`.

`/to-spec [focus]` and `/skill:to-spec [focus]` synthesize existing conversation context. In an enabled, appropriate scope, agents save a concise specification and a few linked issues through `project-backlog`. Otherwise they return an unsaved conversational draft. They do not initialize another tracker or put records in a different scope.

This adaptation drops the upstream setup requirement, mandatory test-seam interview, exhaustive user-story template and automatic external publication. It preserves accepted requirements, unresolved questions and deferrals separately. New issues stay To Do; neither the command nor its output authorizes implementation. Existing TODO files are not migrated.

Before accessing records, the skill requires the read-only `project-backlog enabled` probe; opt-out and invalid/unavailable stores receive an unsaved draft without initialization. Qualified context links preserve project/stream ownership; native parent/dependency fields remain same-store only. Optional `/to-tickets` handles a deliberate approved breakdown, reusing issues created here rather than duplicating them. See [the planning integration contract](../to-tickets/README.md).

The prompt alias only loads the skill; it is not a new orchestration engine. Runtime and record access are inherited from the existing scoped CLI. The skill remains explicit-only.

## Checks

- `PI_SPEC_CORE=/path/to/pi-monorepo/dist/core node --test tests/pi-to-spec.test.mjs` checks Pi's actual resource loaders and argument expansion. `PI_SPEC_AGENT_DIR` can select deployed resources.
- `PI_SPEC_SDK=/path/to/pi-monorepo/dist/index.js PI_SPEC_LIVE=1 node --test tests/pi-to-spec-live.test.mjs` runs the opt-in model acceptance test. It uses a Corda-derived conversation fixture and disposable scope records, with no general-purpose execution/file tools or live project access. It checks saved spec fidelity, linked To Do issues, repeat-run reuse and disabled-scope fallback. The test requires the already installed `project-backlog` pilot wrapper and configured Codex model; it installs nothing.

The live test is probabilistic behavioral evidence, not a guarantee that every model or future conversation will obey the instructions. Its retained artifact path is printed for inspection.
