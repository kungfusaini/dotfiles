# Media visualizer icon study

Visual-only, self-contained HTML prototype. This is **not** deployed Waybar
configuration. It does not access audio, MPRIS, Spotify, the microphone or any
external resources. In the original `index.html`, bar motion is simulated.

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
it is not enabled at login. Preview edits do not change the live bar; production
integration and any subsequent resizing have separate approval steps.

## Actual native preview

`native.html` uses captured pixels from the real Waybar/CAVA module, not a CSS
animation. Its loop is 36 actual rendered frames driven by a changing
synthetic audio mix in the isolated test desktop. Bass, treble and silent
buttons select still captures. No personal playback/microphone is recorded.
The current-size option shows the captured 61 × 30 px module footprint
(including padding). The default compact study compresses that same recording
horizontally to 31 × 30 px, retaining all five bands and the original height.
Both have a corresponding 4× view. This is a sizing mockup, **not** proof that
GTK/Waybar can apply the browser's horizontal image scaling to its text widget;
actual native compact rendering still needs implementation and verification
before deployment. The live bar remains at the current size.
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

It verifies unmodified source assets, the 31/61 px comparison, unchanged height,
4× detail, real recorded frame changes, the three still states, stable volume
placement, accessible controls, reduced motion and narrow layout.
This preview does not resize the live Waybar or change media shortcuts.
