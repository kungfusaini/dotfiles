# Ardour Musical Sketch workspace

The `Musical Sketch` session template is deployed by Home Manager from
`home/config/ardour/musical-sketch.template`. It uses Ardour's built-in
ACE Reasonable Synth (default piano), a stereo master, a tall MIDI lane,
and only the bars/beats ruler. No external instruments or MIDI hardware are
required. The template was based on Ardour 9.7's native template export;
it deliberately excludes recordings, engine/device selection, plugin state
paths, control surfaces, and saved window positions.

On first activation while Ardour is closed, `home/scripts/ardour-sketch.py`:

- Hides the editor mixer/list/properties panels, recording/punch toolbar,
  secondary clock, and optional auxiliary toolbar groups.
- Selects the pencil tool, quarter-note grid, snapping, and a closer zoom.
- Creates `~/Music/ardour/Musical Sketch/Musical Sketch.ardour` with a blank
  four-bar MIDI region named **Your first idea** and the instrument loaded.
- Leaves the existing 125% scale, audio configuration, and sessions alone.

The layout migration is marked by `~/.config/ardour9/.musical-sketch-layout-v1`.
Later changes to panel visibility are respected: this is a starting point,
not a permanent restriction. An existing `Musical Sketch` folder is never
replaced. The session and MIDI file are ordinary editable user music, not
Home Manager symlinks. The managed template is read-only; save customized
session templates under another name.

## First use

Open **Musical Sketch**. Click inside **Your first idea** to draw a note;
vertical position chooses pitch, horizontal position chooses time. Stack
notes vertically for a chord. Press **Space** for play/stop and **Ctrl+S**
to save. No recording or track arming is needed for drawing MIDI notes.

For another song, choose **Musical Sketch** in the new-session template
list. Session templates preserve instruments and track layout, not musical
regions: draw a region across the piano lane before entering notes in a new
session. The first-use starter already includes that blank region.

## Reveal more when needed

- **Shift+E**: editor mixer (instrument/effects and mixer strip).
- **Shift+L**: editor list.
- **Shift+P**: editor properties.
- **Shift+S**: timeline summary.
- **View → Rulers**: restore tempo, markers, timecode, etc.
- Right-click the transport toolbar to restore hidden toolbar groups.
- **Session → Add New Track, Bus, VCA or Foldback**: add another instrument.

## Surge XT: categorized synth sounds

Surge XT is installed alongside the existing SoundFont player, not instead of
it. Add a **separate MIDI track** with the native **Surge XT (VST3)** as its
instrument (not **Surge XT Effects**); leave the existing track and recorded
regions alone. VST3 is the format verified here with real MIDI/audio and a
GUI session reopen; the separately shipped LV2 format is not the tested track.
Open the instrument's own interface, then click the patch-name display to
browse factory categories or use its magnifying-glass search. Start with bass,
keys and pads for R&B; the synth does not load the FluidR3 SoundFont.

Factory presets and wavetables come from the packaged Surge data. Save your
own patches through Surge's user-preset controls, never into the Nix store.
No session, samples, project folders or existing instruments are moved or
rewritten by installing it. A currently running Ardour may need a plugin
refresh or a saved, closed and reopened session to discover the new plugin.

[Surge XT patch-browser manual](https://surge-synthesizer.github.io/manual-xt/)

## Verification

`python3 -m unittest discover -s tests -p 'test_ardour_*.py'`

`tests/surge_session_fixture.py`, run through `private-x11-run` with explicit
source-session and Ardour/Surge/JACK package paths, creates a new blank native
track on a private copy. Its MCP control surface exists only in that isolated
network namespace; it is never enabled in the actual session. The probe tests
an add-only snapshot transplant, reopens it in Ardour's real GUI engine, and
records the new track's own output after adding a private test note. Its
exported route and playlist remain blank; no test MIDI is adopted into music.

The real Ardour GUI was exercised on an isolated Xvfb display with temporary
preferences and a private PulseAudio null sink (no microphone or hardware
output). Drawing a chord and playing it produced nonzero stereo PCM at the
private sink. The starter was visually checked at 125% scale. CLI session
utilities in this Ardour build aborted during teardown, so activation does
not depend on them; session/template files are also checked in the GUI.

Upstream references:
- https://manual.ardour.org/working-with-sessions/session-templates/
- https://manual.ardour.org/working-with-midi/add-new-notes/
- https://manual.ardour.org/ardours-interface/main-menu/View-menu/
