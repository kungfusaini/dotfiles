# Playback visualizer

The native Waybar `cava` module sits immediately before the volume control. It
uses the already packaged libcava engine, not a custom capture/FFT process or a
browser connection. Five mono bands cover 50 Hz–10 kHz, low frequencies on the
left and high frequencies on the right, with smoothing and a 24 fps update cap.

## Input and privacy

`method = pipewire`, `source = auto` selects **the default playback sink's monitor**,
not the default input or microphone. WirePlumber moves it when the default output
changes, and chooses a fallback when that output disappears. Capture is passive
(`active = 0`), so the visualizer alone does not keep an idle output device awake.
The isolated test
asserts both behaviors and checks that all incoming CAVA links originate from
`Audio/Sink` nodes, even with a different default microphone configured.

Analysis is local and transient. No captured samples are written, no networking
or external service is involved, and there are no new click/playback actions.
This is a monitor of the mixed output, not the MPRIS-selected player: music,
browser sound, calls and notifications on that output can all affect it. Apps
routed to other outputs are not included. It is not an acoustic loudness meter
or a guarantee that a muted/zero-volume device is physically making sound.

## Presentation

Active bars use the existing green; after three seconds with no input, five
short grey bars remain in place. The native lightweight frontend uses eight
stepped Unicode levels rather than the HTML prototype's smoothly scaled shapes.
The accepted compact version reserves a **31px** content box, rather than the
original ~61px footprint. A tiny named `Cava Compact` icon font provides 3px
strokes on a fixed 6px pitch. At the unchanged 12px CSS font size, its eight
ink heights match the original DejaVu block range (~2–14px). The five strokes
paint 27px; the remaining width provides breathing room. Gaps are in each
glyph's advance, not extra space characters, so all states keep the same width.
No bands are dropped, clipped or ellipsized.

The explicit immutable `cava.conf` base prevents libcava trying to create its
own mutable `~/.config/cava/config` (and failing on a fresh home). Actual input
and analysis parameters live in the Waybar module configuration, except the
passive input flag which libcava reads from its base config. `bar_delimiter`
is explicitly zero: libcava's raw default delimiter would otherwise be decoded
as extra full-height bars. Silent colour is set in the idle Pango markup, not
`#cava.silent` CSS: Waybar 0.15.0 can retain that class when active frames resume.

The raw frontend avoids introducing a custom renderer, shader/GPU surface, a
standalone analyzer daemon, or another UI toolkit. Native GTK labels cannot use
the browser preview's image scaling; simply removing spaces made the standard
block glyphs merge. Rather than fork Waybar, the locally packaged font uses
FontTools' FontBuilder/TTGlyphPen at **build time only** to create eight original
rectangle glyphs. No third-party outlines are copied. Build checks verify the
cmap, constant advance, each outline's bounds and vertical metrics; fixed font
timestamps make generation reproducible. Home Manager registers this named
face without changing any default text font. Only `#cava` selects it. It does not promise the exact
rounded geometry of the visual study. Accepted study source remains at
`docs/prototypes/media-visualizer/`.

## Focused verification

Evaluate the final merged configuration, not just the source JSON:

```sh
nix eval --json .#nixosConfigurations.kirax1.config.home-manager.users.sumeet.programs.waybar.settings.mainBar \
  | python3 tests/test_waybar_visualizer.py
```

Run the opt-in live test from the repository root:

```sh
runner=$(nix build --no-link --print-out-paths --impure --expr '
  let f = builtins.getFlake (toString ./.); c = f.nixosConfigurations.kirax1;
  in import ./tests/waybar-visualizer.nix {
    inherit (c) pkgs; homeConfig = c.config.home-manager.users.sumeet;
  }')
"$runner/bin/waybar-visualizer-test"
```

The runner uses `private-x11-run`: private filesystem/network namespaces,
private X11/Wayland/session-bus/runtime sockets, a headless labwc compositor,
private PipeWire/WirePlumber and synthetic audio sinks. No host sound devices,
real playback, recording, visible windows or global input are used. Synthetic
100 Hz and 6 kHz tones excite opposite bars. Screenshots, graph and CPU samples
are retained under the cache directory printed by the isolation helper.
The test verifies five bars, real frequency response, idle/active/idle
transitions, stable layout, output switching, output-disconnect recovery,
monitor-only links, five separate 3px strokes and the compact native footprint. CPU figures cover the private CAVA-only bar, not a claim
about the complete live desktop or battery life.

Sources:
- [Waybar 0.15 CAVA module](https://github.com/Alexays/Waybar/blob/0.15.0/man/waybar-cava.5.scd)
- [Packaged libcava PipeWire capture](https://github.com/LukashonakV/cava/blob/v0.10.7-beta/input/pipewire.c)
- [Pango stretch/font selection](https://docs.gtk.org/Pango/pango_markup.html)
- [FontTools FontBuilder](https://github.com/fonttools/fonttools/blob/main/Lib/fontTools/fontBuilder.py)
