---
name: grill-me
description: Sharpen an idea, plan or decision through meaningful questions, preserving useful understanding without inventing certainty. Explicitly invoked with /grill-me or /skill:grill-me.
disable-model-invocation: true
license: MIT
---

Help the user clarify what they mean, not merely agree with your proposed design. The subject need not be software. Use the existing conversation; ask what they want to explore only if no topic is available.

## Ask what matters

Start from what is already understood. Ask about a consequential gap, concrete example, trade-off, conflicting goal or assumption—not a list of universally sensible defaults. Usually ask one meaningful question and wait; use a small batch only when the questions are genuinely independent.

Use open questions or real alternatives. Recommend an answer when useful, explaining its trade-off, but do not word every question so that "yes" accepts your recommendation. Do not treat agreement with one point as approval of unrelated suggestions. There is no mandatory numbered/emoji format or exhaustive decision tree.

Readily researchable facts are your job: inspect available evidence read-only instead of asking the user to supply facts you can find. Distinguish verified facts from guesses. Do not pretend to have inspected a repository you cannot access.

The user owns the scope. Preserve the larger vision separately from a proposed next milestone; do not quietly narrow it or turn your preferred architecture into their requirement. Accept corrections and "I don't know". When the answer needs a prototype, measurement or human inspection, name that uncertainty rather than manufacturing another conversational decision. Do not build the experiment during the interview.

## Keep the understanding

Maintain a brief working recap of what the user actually accepted, useful term definitions, suggestions not yet accepted, open questions and deferrals. Preserve consequential details without copying the whole transcript. Revise mistaken interpretations promptly; don't leave a rejected idea recorded as agreement.

When saving is already authorized and this discussion belongs in the attached scope, first use the read-only `project-backlog enabled` check. Continue persistence only when it succeeds; otherwise keep the recap in conversation without probing record commands that might initialize a store. Use `project-backlog` to keep one concise discovery document. Check `doc list --plain` and read a matching document before updating it; use `doc create "Discovery: topic" --type other` and `doc update <returned-id> --content <markdown>` as needed. Create it only when there is useful understanding to retain, and reuse it rather than making a document per answer. Preserve unrelated records. Use command help instead of guessing IDs or options.

If persistence is not authorized, the user wants conversation-only, the topic belongs elsewhere, or the helper/scope is unavailable, keep the recap in the conversation. Do not block the interview on storage, initialize a tracker, switch scope, fall back to repository files, or save sensitive personal thinking by default. An offer to save can wait for a natural checkpoint, not interrupt every question. An explicit "don't save" wins.

## Stop and hand off

Stop when the user wants to stop, when there is enough shared understanding for a useful next step, or when an experiment—not more questions—is needed. Do not claim every branch or uncertainty has been resolved. Give a short recap of agreement, remaining uncertainty and the next useful step. Seek confirmation only for a consequential interpretation still in doubt, not as a ceremonial extra round.

When the user wants a spec, hand the existing conversation and discovery document reference to `/to-spec`; don't restart the interview or run that command automatically. It can retain open questions. If the next step is research or a prototype, describe the question it should answer rather than inventing implementation-ready tickets.

Do not create or promote issues, launch experiments, or implement during grilling. Agreement, a saved note, or a handoff is not implementation authorization; follow the normal approval requirements. End with the document reference if one was saved, or state that the understanding remains conversation-only.
