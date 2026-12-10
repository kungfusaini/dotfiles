# Media visualizer icon study

Visual-only, self-contained HTML prototype. This is **not** deployed Waybar
configuration. It does not access audio, MPRIS, Spotify, the microphone or any
external resources. All bar motion is simulated.

The mock top bar shows a 21 × 18 px five-bar icon immediately before the volume
indicator, using the existing Waybar colours. A 4× detail view and three preview
buttons show playing, quiet and paused states. Reduced-motion preferences disable
continuous animation; hidden pages pause animation.

Open `index.html` directly in a browser, or serve just this directory:

```sh
python3 -m http.server 18764 --bind 127.0.0.1 --directory docs/prototypes/media-visualizer
```

With that loopback preview running, verify headlessly from the repository root:

```sh
pi-browser open http://127.0.0.1:18764/
pi-browser run-code --filename "$PWD/tests/media_visualizer_preview.js"
pi-browser close
```

Tests check playing motion, quiet heights, paused stillness, fixed footprint,
accessible selection, reduced motion and narrow-screen overflow. No playback or
global keyboard input is used. The review server launched for this session is a
transient `media-visualizer-preview.service` user unit, limited to four hours;
it is not enabled at login. System-wide integration and real audio input remain
separate approval steps.

## Actual native preview

`native.html` shows captured pixels from the real Waybar/CAVA module, not a CSS
approximation. Its loop is 36 actual rendered frames driven by a changing
synthetic audio mix in the isolated test desktop. Bass, treble and silent
buttons select still captures. No personal playback/microphone is recorded.
The icon is shown at its captured 61 × 30 px module footprint (including
padding) and at 4×; this intentionally exposes the wider, stepped native shape.
The original concept remains unchanged apart from a comparison link.

Generate the opt-in runner described in `docs/waybar-visualizer.md`, then run:

```sh
"$runner/bin/waybar-visualizer-test" --preview
```

The isolation helper prints the retained capture directory. Copy only its
`native-playing.gif`, `native-{bass,treble,silent}.png` and `native-preview.json`
into this directory's `rendered/` subdirectory. Generated captures are ignored
by Git; runtime graphs/logs/audio fixtures must not be served or committed.
The metadata records frame count, timing, dimensions and synthetic provenance.

With the preview server running, the focused browser check is:

```sh
pi-browser open http://127.0.0.1:18764/native.html
pi-browser run-code --filename "$PWD/tests/native_visualizer_preview.js"
pi-browser close
```

It verifies native-size assets, real recorded frame changes, the three still
states, stable layout, accessible controls, reduced motion and narrow layout.
This preview does not activate the live Waybar or the pending media shortcuts.
