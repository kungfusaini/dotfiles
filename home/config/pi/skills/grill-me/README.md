# grill-me for Pi

Adapted from Matt Pocock's MIT-licensed skills at revision
`abeeaf95660ba9e8b7c753eb38f441ca707a8823`:

- https://github.com/mattpocock/skills/blob/abeeaf95660ba9e8b7c753eb38f441ca707a8823/skills/productivity/grill-me/SKILL.md
- https://github.com/mattpocock/skills/blob/abeeaf95660ba9e8b7c753eb38f441ca707a8823/skills/productivity/grilling/SKILL.md
- Usage guidance: https://www.aihero.dev/skills-grill-me

This local adaptation keeps explicit invocation, user-owned scope, read-only
fact-finding and approval boundaries, but replaces mandatory yes-to-recommendation
rounds and exhaustive-tree completion with a few consequential questions. It
uses existing conversation context rather than restarting discovery.

When saving is authorized and appropriately scoped, the agent keeps one concise
Backlog discovery document. Otherwise the interview and recap remain in the
conversation, without setup or an implicit permission to save personal thinking.
Accepted decisions, suggestions, unknowns and deferrals stay distinct. Corrections
replace mistaken interpretations; the interview can stop for a prototype or when
the user has enough.

`/grill-me [topic]` and `/skill:grill-me [topic]` remain available. A handoff to
`/to-spec` carries the conversation and document reference, not another interview.
The skill does not create issues, run experiments or implement. The full upstream
MIT notice is retained in `LICENSE`.

## Checks

`PI_GRILL_CORE=/path/to/pi-monorepo/dist/core node --test tests/pi-grill-me.test.mjs`
checks actual Pi skill/prompt loading and argument expansion. `PI_GRILL_AGENT_DIR`
can select deployed resources.

The opt-in `tests/pi-grill-me-live.test.mjs` uses a configured Codex model and a
constrained records-only tool against disposable scope data. Set `PI_GRILL_SDK`
to the installed `dist/index.js` and `PI_GRILL_LIVE=1`. It exercises corrections,
unknowns, stop/handoff, reuse, refusal to persist and unavailable-scope fallback;
it never exposes live project records or general execution tools. Retained
artifacts support qualitative review of the questions, not a claim that every
model or conversation will behave identically.
