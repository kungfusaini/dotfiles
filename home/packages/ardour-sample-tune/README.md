# Analyse Sample Tuning

A local Ardour 9 Editor Action. Select 1–16 mono/stereo audio clips on the
**timeline**, stop playback, and run **Analyse Sample Tuning**.
It reads the beginning, middle and end of each clip/channel (up to two seconds
each) directly from Ardour's current selection. No export or file picking.

The result shows an estimated shared tuning offset relative to A=440 equal
temperament, its opposite correction in cents, and a pitch percentage. It offers
to open Ardour's normal **Pitch Shift** dialog. **Enter the displayed amount
manually**: this action cannot prefill that dialog and never modifies clips,
playlists, source files, Undo history, or session XML. No Ardour rebuild/patch.
The cents and percentage are alternative representations, not two adjustments.
Leave octaves and semitones at zero when applying a cents-only correction.

## Enable once

Use **Edit → Scripted Actions → Manage**, choose an unused action slot, and add
**Analyse Sample Tuning**. Ardour discovers it under
`~/.config/ardour9/scripts/`. If the running script manager has cached its list,
save/restart Ardour first. Do not overwrite occupied action slots.

## What it can and cannot do

- Estimates **global detuning**, not key matching, chord replacement,
  independent-string correction, or guaranteed musical compatibility.
- Reads current selected audio, including existing offline shifts and trims,
  rather than the unedited whole source. Mixer processing is not analysed.
  Region FX and locked clips are refused; region effects may obscure tuning.
- Uses librosa's polyphonic spectral peaks / tuning histogram methods with
  conservative concentration and cross-passage/channel/clip agreement checks.
  Silence, noise, half-semitone ambiguity and inconsistent tuning are refused.
  Harmonics, bends, vibrato, inharmonic strings and mixed instruments can still
  bias an estimate. Audition results; measurements are not a musical verdict.
- Every selected clip must have enough reliable measurements; none is silently
  skipped. If selected clips differ in tuning, analyse them separately.
- Within 2 cents is reported as already tuned, with no pitch dialog opened.
- Analysis occupies the GUI thread briefly; stop playback before running it.
  Reads are cancellable; the bounded analysis subprocess itself is synchronous.
- Audio stays local. Private OS temporary float snippets are removed after
  success, refusal, cancellation and handled errors. Abrupt termination may
  leave OS temporary files. Numba's compiled cache uses XDG cache storage.

## Verification

Package build runs synthetic polyphonic offset, changing-note, silence/noise,
inconsistent region/channel, half-semitone and malformed-input tests plus Lua
syntax checking. `probe.py`/`probe.lua` run through `private-x11-run` against
real Ardour current-region reads on a generated task-owned fixture. They check
cancellation, declining/accepting the normal-dialog handoff, exact unchanged
region state and no new source files. The GUI selection/dialogs are mocked;
actual dialog presentation is a human handoff, not claimed as GUI-tested.
Never run mutation probes on the user's live session.

The earlier direct-render approach was abandoned after an isolated Ardour 9.7
Lua Rubberband test returned shortened audio. This action does not invoke that
API. It leaves correction to Ardour's existing interactive command.

References:
- https://manual.ardour.org/lua-scripting/
- https://librosa.org/doc/main/generated/librosa.piptrack.html
- https://librosa.org/doc/main/generated/librosa.pitch_tuning.html
