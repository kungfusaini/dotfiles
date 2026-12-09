# Musical selection and listening checkpoints

## Start with the intended outcome

Clarify only uncertainties that change the edit: audio loop versus MIDI
recreation, musical figure, whether recorded timing should stay natural, and
whether an intro-once variant is wanted. Do not make the user supply BPM, meter
or exact source timestamps just to get started. Perform safe inspection yourself.
Ask for human musical judgment when analysis cannot establish the intended entry.

Begin with one promising candidate, not dozens of exports. Preserve originals
and accepted variants. Extract the smallest bounded source excerpt that contains
reference, candidate and context after its end. Keep all source-time offsets.

## Four independent checks

- **Seam/rhythm:** repeated playback has no unintended gap, click or hiccup.
  Sample adjacency, endpoint amplitude and a small fade are technical evidence,
  not proof of correct groove. Equal durations do not imply equal musical phases.
- **Arrangement/texture:** instruments present just after the end should agree
  with those just after the beginning. Do not loop an initial solo into a later
  accompanied phrase and expect a fade to fix the reset. Search later in the
  instrumental section, avoiding unwanted vocals and transitions.
- **Phrase entry:** a seamless cyclic rotation may still begin mid-riff. Ask
  which figure should be heard first. Compare the very first sound/pickup in a
  reference with the candidate; an arbitrary offset can remove the important
  note. A beat/downbeat is not necessarily the phrase beginning.
- **Intro transition:** use the actual arrangement build once, then repeat the
  established accepted cycle. Prefer source-continuous joins and exact cycle
  preservation to inventing a crossfade. Distinguish a finite arranged export
  from endless playback and report where the player/DAW should start looping.

Track acceptance separately for these checks. “Amazing loop” can mean seam and
texture accepted, not yet phrase entry. Explicit later revisions override earlier
assumptions. Replays do not alter files. User feedback about instrumentation is
better evidence than a high similarity score.

## Timing analysis without false certainty

Aubio/other beat trackers can settle on subdivisions, miss early beats, drift or
choose half/double tempo. Use onset/beat output as support. Spectral or pitch-class
recurrence can suggest repeated material but does not identify instrumentation,
bar numbers, musical completion or a human's preferred entry. State which facts
were measured, inferred or actually auditioned.

When comparing audio boundaries, inspect context on both sides and over a useful
phrase, not only one quiet sample. Natural recordings need not fit a guessed
constant grid. A phrase-average BPM calculated from an assumed beat count is
conditional: e.g. “128.7 BPM if this is 16 quarter notes,” not “the song is 128.7.”
Only stretch to a requested grid after approval; record method, ratio, output
length and any padding/trimming. Never make a timing correction implicitly.

## Exact rotation and source-continuous intros

For a loop of N frames and desired start at frame K inside it, output
`loop[K:N] + loop[0:K]`. This preserves N and all PCM. The original seam moves
inside the cycle; the new repeat seam is originally adjacent audio. Verify the
inverse and preview; this cannot fix a bad original seam or a wrong musical K.

For an intro→rotated-loop variant, establish a source occurrence S of the new
entry. If the loop's first context equals source[S:], prefix source[:S]. The
intro's last frame and loop's first frame then follow the actual recording.
Verify context, sample format and source provenance; a source hash alone does
not prove a separately supplied analysis WAV has the right origin. If the loop
was stretched, faded at the new entry or decoded differently, exact matching may
fail. Diagnose instead of normalizing/crossfading automatically.

## Reference case: Ventura Highway

This is a worked lesson, **not reusable timestamps**:

1. Initial opening-loop candidate was rejected because rhythm guitar was absent
   at its start. Mathematical endpoint continuity did not make it musically good.
2. A later 7.37s cycle was accepted as seamless with established accompaniment,
   then found to start partway through the desired phrase.
3. A first rotation matched an opening reference starting 120ms into the song;
   user rejected it. Comparing from time zero, including the pickup, yielded a
   different entry accepted after replay.
4. Exact circular rotation preserved the accepted cycle. Prefixing the actual
   opening to its verified source entry produced an intro-once→loop variant;
   user called it perfect.

Artifacts belong to the Music stream's personal sample study; detailed evidence
and prototypes remain in its Nix repository docs/tests and scoped Backlog
TASK-6 through TASK-9. No audio is bundled with this skill and no timing numbers
should be assumed to apply to another recording, release or song.

## Boundaries

Use the user's listening judgment, not repeated confident guesses. Do the
mechanical work yourself; don't ask the user to enter notes, count exact frames
or manually operate a DAW when tools can do it. Stop when the agreed outcome is
accepted or a real authorization/access/judgment boundary needs user attention.

Keep DAW control separate. Existing Ardour MCP can support edits, but installed
versions expose different tools and asynchronous state. Control-plane success
is not rendered-audio proof. No source-file overwrites, live-session XML changes,
network exposure, purchases, plugin changes, uploads or new profiles are implied
by an audio-loop request.

Primary tool references:
- https://aubio.org/manual/latest/cli.html
- https://ffmpeg.org/ffmpeg.html
- https://ffmpeg.org/ffplay.html
- https://manual.ardour.org/using-control-surfaces/mcp-http/
