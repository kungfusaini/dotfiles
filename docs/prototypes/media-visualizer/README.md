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
