# System audio defaults

Choose input and output independently. Applications should use **Default / System
default**, rather than a named hardware device. A change applies to future clients
and moves existing PipeWire-Pulse playback or microphone streams, including paused
ones. No virtual audio device or second routing daemon is introduced.

## Controls

- Click Waybar volume: select system output.
- Right-click Waybar volume, or click its microphone indicator: select system mic.
- App launcher: **System sound output** and **System microphone** open the same selectors.
- The existing double-press microphone key also uses the shared input selector to
  move ongoing call streams; single press still toggles microphone mute.
- Escape cancels. The current device is marked `(current)`. Volume and mute are
  preserved. Monitor sources are not microphone choices, and microphone selection
  never moves visualizer/screen-share/system-audio capture streams.

Outputs: laptop speakers, Sony headphones when connected, and the manually
selectable 3.5 mm jack (plus other connected outputs such as HDMI). Inputs: laptop
microphone and headset microphone when exposed by WirePlumber. Bluetooth call
profile autoswitch remains enabled; playback codecs remain adaptive LDAC or the
existing controller-gaming AAC policy.

## Routing ownership

`hosts/kirax1/modules/desktop/audio.nix` enables native follow-default/moving-stream
policy and disables remembered per-application targets, using the setting names
of the pinned WirePlumber 0.5.14. Explicit app device choices can still pin new
streams: select System default in each app once. The picker additionally moves
existing Pulse streams, including explicitly pinned ones. Direct ALSA/JACK clients
and applications that destroy/recreate their streams or refuse movement cannot be
promised the same behavior; errors are reported, not silently declared successful.

The laptop-mic guard only repairs a missing internal-card profile. It no longer
rewrites the default microphone every two seconds. WirePlumber owns default
selection and hotplug fallback. A remembered explicit device choice takes priority;
this is not a new daemon that forces every reconnect to override your choice.

The CS42L45 UCM workaround keeps the jack selectable despite broken sensing. Its
automatic priority is now below laptop speakers, not above them. Physical
plug/unplug detection is **not repaired**. A previously explicit jack selection
remains valid; lowering priority does not erase user preferences.

Sony setup ignores output-monitor capture and never automatically power-cycles
the whole Bluetooth adapter or restarts all audio. Failed setup reports failure
and waits for a new connection; genuine recording defers setup with backoff.
See [Sony policy](sony-headset-gaming-audio.md).

## Automatic Sony connection

Home Manager configures Blueman's built-in AutoConnect list for the paired Sony
only. The already-running applet loads this setting without a new reconnect
daemon. It attempts normal audio/input connection at applet startup, adapter
power-on and every 60 seconds; already-connected devices are skipped. Taking the
earbuds out of their case can therefore take up to the next retry, plus Bluetooth
connection time. Pairing/trust alone did not configure these retries.

It does not force a codec, change routing defaults, reset the adapter, or guarantee
connection when the earbuds are unavailable or refuse it. Failed attempts still
use some radio activity; battery impact has not been measured. Retry behavior is
from [Blueman's AutoConnect implementation](https://github.com/blueman-project/blueman/blob/2.4.6/blueman/plugins/applet/AutoConnect.py).

## Verification and remaining acceptance

- Unit tests: `python3 -m unittest discover -s tests -p 'test_audio_output_picker.py' -v`.
- `tests/audio-defaults.nix` starts private PipeWire, WirePlumber and Pulse servers
  inside the Nix sandbox with no sound hardware. It uses the actual declarative
  routing fragment, synthetic outputs/mics and persistent Pulse clients. It checks
  native default following, pinned-stream migration, independent directions,
  system-audio capture preservation, removal fallback, and reconnect selection
  without restarting the clients. It does not start an X server or touch live audio.
- Physical Sony connection/call-profile behavior and Teams hotplug/call behavior
  require post-deployment testing. Synthetic Pulse clients are not proof that
  Teams itself handles every WebRTC device-change event correctly. If native
  defaults demonstrably fail there, assess stable virtual endpoints separately.

Implementation: `home/scripts/desktop/audio-output-picker.py`, packaged once in
`home/modules/microphone.nix` and shared by Waybar, launcher entries and mic key.
CLI: `audio-output-picker [--input] [--select DEVICE | --cycle]`.

References:
- [WirePlumber default following and target restoration](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/settings.html)
- [WirePlumber Bluetooth policy](https://pipewire.pages.freedesktop.org/wireplumber/daemon/configuration/bluetooth.html)
