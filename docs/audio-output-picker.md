# Audio output picker

Click Waybar's volume icon, then click an output (or select with arrow keys and
Enter). Escape cancels. The current default is marked `(current)`.

Selecting an output sets the default for future playback and explicitly moves
all existing PulseAudio/PipeWire-Pulse playback streams, including paused ones.
This covers normal Stremio, Pegasus and Spotify playback; clients bypassing
PipeWire-Pulse (for example direct ALSA/JACK clients) are not moved.
Volume and mute settings are left unchanged. Unplugged outputs are hidden;
outputs with unknown availability remain selectable.

On kirax1, `3.5 mm speakers / headphones` is the laptop's analog jack, and
`Laptop speakers` is the built-in output. The CS42L45 UCM workaround in
`hosts/kirax1/modules/desktop/audio.nix` keeps the analog jack manually selectable
because its physical jack detection reports unplugged incorrectly. It does not
repair sensing or provide reliable plug/unplug switching.

Implementation: `home/scripts/desktop/audio-output-picker.py`, packaged by
`home/modules/waybar.nix` with Wofi, pactl, Python and notify-send. No dependency
on the source checkout at runtime. Failures produce a desktop notification.

Headless tests: `tests/audio-output-picker.nix` (or run
`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p test_audio_output_picker.py -v`).
