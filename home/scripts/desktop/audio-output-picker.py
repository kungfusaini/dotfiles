#!/usr/bin/env python3
"""Select the system output or microphone and move existing app streams."""
import argparse
import json
import subprocess
import sys


def pactl(*args, check=True):
    return subprocess.run(
        ["pactl", *args], text=True, capture_output=True, check=check,
        timeout=10,
    )


def audio_list(kind):
    return json.loads(pactl("--format=json", "list", kind).stdout)


def available(device):
    ports = device.get("ports", [])
    return not ports or any(p.get("availability") != "not available" for p in ports)


def microphone(device):
    # Pulse exposes a monitor source for every output. Never offer those as mics.
    return (not device.get("monitor_source")
            and device.get("monitor_of_sink") in (None, 4294967295)
            and not device["name"].endswith(".monitor"))


def label(device):
    name = device["name"]
    if name.startswith("alsa_output.pci-0000_00_1f.3-platform-sof_sdw."):
        if "__Headphones__" in name:
            return "3.5 mm speakers / headphones (manual)"
        if "__Speaker__" in name:
            return "Laptop speakers"
    if name.startswith("alsa_input.pci-0000_00_1f.3-platform-sof_sdw."):
        return "Laptop microphone"
    if name.startswith(("bluez_output.", "bluez_input.")):
        return " ".join(device.get("description", name).split()) + (" microphone" if name.startswith("bluez_input.") else " headphones")
    return " ".join(device.get("description", name).split())


def choices(devices, default, input_mode=False):
    return {
        f'{label(d)}{" (current)" if d["name"] == default else ""} [{d["index"]}]': d["name"]
        for d in sorted(devices, key=label)
        if available(d) and (not input_mode or microphone(d))
    }


def movable(stream, input_mode, monitors=()):
    props = stream.get("properties", {})
    # Moving a visualizer/screen-share/system-audio capture to a microphone
    # would change its meaning. Only move actual microphone capture streams.
    return not input_mode or (stream.get("source") not in monitors
                              and str(props.get("stream.capture.sink", False)).lower() != "true")


def switch_device(name, input_mode=False):
    device_kind = "source" if input_mode else "sink"
    stream_kind = "source-outputs" if input_mode else "sink-inputs"
    move = "move-source-output" if input_mode else "move-sink-input"
    devices = audio_list(device_kind + "s")
    monitors = {d["index"] for d in devices if input_mode and not microphone(d)}
    device = next((d for d in devices if d["name"] == name and available(d)
                   and (not input_mode or microphone(d))), None)
    if device is None:
        raise RuntimeError("That device is no longer available. Open the picker again.")
    pactl("set-default-" + device_kind, name)
    failures = []
    for stream in audio_list(stream_kind):
        if stream[device_kind] == device["index"] or not movable(stream, input_mode, monitors):
            continue
        result = pactl(move, str(stream["index"]), name, check=False)
        if result.returncode:
            failures.append(stream["index"])
    if failures:
        remaining = {s["index"] for s in audio_list(stream_kind)
                     if s[device_kind] != device["index"] and movable(s, input_mode, monitors)}
        if remaining.intersection(failures):
            raise RuntimeError("Default selected, but some app audio could not be moved.")


def switch_output(name):
    switch_device(name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", action="store_true", help="Choose the system microphone instead of output")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--select", metavar="DEVICE", help="Select by stable device name without a menu")
    mode.add_argument("--cycle", action="store_true", help="Switch to the next available device without a menu")
    args = parser.parse_args()
    select = (lambda name: switch_device(name, True)) if args.input else switch_output
    if args.select:
        select(args.select)
        return
    kind = "source" if args.input else "sink"
    default = pactl("get-default-" + kind).stdout.strip()
    items = choices(audio_list(kind + "s"), default, args.input)
    if not items:
        raise RuntimeError("No audio devices are available.")
    if args.cycle:
        names = list(items.values())
        if len(names) < 2:
            raise RuntimeError("No other audio device is available.")
        select(names[(names.index(default) + 1) % len(names)] if default in names else names[0])
        return
    result = subprocess.run(
        ["wofi", "--dmenu", "--prompt", "Microphone" if args.input else "Sound output",
         "--no-custom-entry", "--width", "560", "--lines", str(min(len(items), 8)),
         "--cache-file", "/dev/null"],
        input="\n".join(items) + "\n", text=True, capture_output=True,
    )
    if result.returncode:
        return
    selected = items.get(result.stdout.strip())
    if selected is not None:
        select(selected)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, ValueError) as error:
        message = str(error)
        print(message, file=sys.stderr)
        subprocess.run(["notify-send", "System sound", message], check=False)
        sys.exit(1)
