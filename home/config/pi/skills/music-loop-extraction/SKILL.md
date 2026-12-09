---
name: music-loop-extraction
description: Extract and refine musical audio loops from recordings, align their phrase beginnings, audition repeats, and build a real-intro-once followed by an accepted loop. Use for sampling songs, clean guitar or drum loops, fixing audible resets, phrase-start alignment, or intro-to-loop variants. Separate audio editing from DAW control; never equate a click-free seam with musical acceptance.
---

# Music loop extraction

Help the user make music, not operate an editor. Use existing FFmpeg and aubio
for decoding, playback and timing analysis; the bundled PCM helper handles
bounded edits and provenance. No new DAW, model service, upload or MCP server is
needed. Follow inherited authorization and playback rules; this skill does not
grant permission to change files, play sound, control a DAW or upload recordings.

Read `references/tools.md` for deployed tool paths and exact commands; read
`references/workflow.md` before selecting or refining a musical boundary.
Resolve bundled paths relative to this skill directory, not the working folder.

## Musical contract

Establish the source and requested musical figure. Keep these checks distinct:

1. **Cycle/seam:** does repetition flow without a click, gap or rhythmic hiccup?
2. **Arrangement:** are the same instruments/texture established at both ends?
3. **Phrase entry:** does the first play begin with the intended figure/pickup?
4. **Intro → loop:** if requested, does the actual opening play once and enter
   the accepted repeating section naturally?

A loop can pass one and fail another. Never call all four solved from a waveform
score, beat estimate, zero crossing, small fade or successful file export.

## Work in small listening iterations

- Inspect and hash the actual local source; preserve it and existing projects.
  Decode a bounded excerpt to a new scratch file, with source-time zero recorded.
  Verify analysis audio corresponds to that exact source, not a stale excerpt.
- Determine when the desired instruments enter. An opening solo cannot be made
  into an established full-texture loop merely by matching its length. Prefer a
  later instrumental repeat when accompaniment is missing at the start.
- Estimate onsets, tempo and recurrence using installed tools. Beat trackers do
  not identify bars, meter or the intended phrase. Check half/double tempo;
  distinguish natural phrase duration from a chosen project grid. Preserve
  recorded timing by default. Request approval before time-stretching.
- Select the smallest useful candidate set. Compare context **before and after**
  both boundaries, not only endpoint amplitude. Pitch/recurrence similarity can
  support a hypothesis but is not instrumentation classification or listening.
- Use short fades only when needed for clicks; fades may create a dip and do
  not fix wrong timing or changing instrumentation. Do not overlap/crossfade
  in a way that silently changes cycle length.
- Make a repeated preview. With permission, play it headlessly using FFplay
  `-nodisp -autoexit`, bounded to a useful duration. Replays reuse the same file;
  “play again” is not authorization to edit it. Stop on user interruption.
- Ask one concrete listening question. Incorporate feedback before making more
  hypotheses. Do not announce a musically perfect loop before user acceptance.

## Preserve the accepted cycle

If the cycle is good but its entry is wrong, **circularly rotate it**, rather than
recutting, stretching or fading a new join. `scripts/loop_pcm.py rotate` preserves
all PCM samples and duration; its inverse must recover the accepted input.

Ask which musical figure should start it. For “the very beginning of the song,”
compare from the actual first sound, including any pickup—not an arbitrary
120 ms later. Play a short original reference, a labelled pause, then the
candidate. Do not guess repeatedly when the intended figure is unclear.
Keep the accepted cycle and rejected rotations separately labelled.

## Intro once, then repeat

Once the user accepts both cycle and phrase entry, offer a separate intro→loop
variant only if requested. Use a verified occurrence of that accepted entry in
the original recording. When the loop's beginning is unmodified source audio,
prefix the source up to that exact frame, then repeat the accepted loop. Verify
PCM context spans the intro join continuously and every later cycle is identical
to the accepted loop. If that check fails, diagnose source offsets, format,
fades or processing; do not silently smooth or normalize away the mismatch.

A finite WAV containing several cycles is a preview/arrangement, **not** an
infinite loop. Record intro length and loop start/end frames for later DAW use.

## Delivery and boundaries

Use new, descriptive variant directories under the user's existing music/sample
area; use XDG cache for scratch. No top-level home folders. Preserve originals,
accepted versions and rejected evidence; deletion/reorganisation is separate.
Record source/output hashes, sample rate, source-relative bounds, rotation,
fades/stretching, preview repetitions and per-check listening status. Keep music
and local evidence out of Git and external services unless separately approved.

The helper requires decoded PCM16 WAV and explicit frame positions; it does not
infer music, resample or change channel layouts. Read its `--help`; it refuses
existing output directories and fails on incompatible intro context. Use the
same PCM decode throughout; avoid repeated lossy encoding or hidden rounding.

Ardour import/control is a separate scope. Discover actual installed tools and
verify readback; do not claim these audio files are already in the session.
Never enable a network control endpoint or edit a live session behind its back.
If GUI testing is needed, use the approved private-X11 harness. Skills/scripts
are not sandboxes and do not weaken global approval or secret-handling rules.
