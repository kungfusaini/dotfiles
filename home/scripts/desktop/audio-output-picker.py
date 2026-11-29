#!/usr/bin/env python3
"""Choose an output for both existing playback streams and future apps."""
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


def available(sink):
    ports = sink.get("ports", [])
    return not ports or any(p.get("availability") != "not available" for p in ports)


def label(sink):
    name = sink["name"]
    if name.startswith("alsa_output.pci-0000_00_1f.3-platform-sof_sdw."):
        if "__Headphones__" in name:
            return "3.5 mm speakers / headphones"
        if "__Speaker__" in name:
            return "Laptop speakers"
    return " ".join(sink.get("description", name).split())


def choices(sinks, default):
    # Include IDs so even identical Bluetooth/USB descriptions stay distinct.
    return {
        f'{label(s)}{" (current)" if s["name"] == default else ""} [{s["index"]}]': s["name"]
        for s in sorted(sinks, key=label) if available(s)
    }


def switch_output(name):
    # Re-read after the menu: a device may have disappeared while it was open.
    sinks = audio_list("sinks")
    sink = next((s for s in sinks if s["name"] == name and available(s)), None)
    if sink is None:
        raise RuntimeError("That output is no longer available. Open the picker again.")
    pactl("set-default-sink", name)
    failures = []
    for stream in audio_list("sink-inputs"):
        if stream["sink"] == sink["index"]:
            continue
        result = pactl("move-sink-input", str(stream["index"]), name, check=False)
        if result.returncode:
            failures.append(stream["index"])
    # Closed streams are harmless; report only failed streams that still exist.
    if failures:
        remaining = {s["index"] for s in audio_list("sink-inputs")
                     if s["sink"] != sink["index"]}
        if remaining.intersection(failures):
            raise RuntimeError("Output selected, but some app audio could not be moved.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--select", metavar="SINK", help="Select a sink by its stable name without opening the menu")
    args = parser.parse_args()
    if args.select:
        switch_output(args.select)
        return
    items = choices(audio_list("sinks"), pactl("get-default-sink").stdout.strip())
    if not items:
        raise RuntimeError("No audio outputs are available.")
    result = subprocess.run(
        ["wofi", "--dmenu", "--prompt", "Audio output", "--no-custom-entry",
         "--width", "520", "--lines", str(min(len(items), 8)),
         "--cache-file", "/dev/null"],
        input="\n".join(items) + "\n", text=True, capture_output=True,
    )
    if result.returncode:
        return  # Escape/closing the picker makes no audio changes.
    selected = items.get(result.stdout.strip())
    if selected is not None:
        switch_output(selected)


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, ValueError) as error:
        message = str(error)
        print(message, file=sys.stderr)
        subprocess.run(["notify-send", "Audio output", message], check=False)
        sys.exit(1)
