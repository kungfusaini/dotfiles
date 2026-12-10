#!/usr/bin/env python3
"""Read-only native chat badge snapshots. Never a notification collector."""
import argparse
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

APPS = ("whatsapp", "slack", "teams")
LABELS = {"whatsapp": "WhatsApp", "slack": "Slack", "teams": "Teams"}
CLASSES = {"com.rtosta.zapzap": "whatsapp", "slack": "slack", "teams-for-linux": "teams"}
ZAPZAP_SERVICE = "dev.sumeet.ChatAttention.ZapZap"
ZAPZAP_PATH = "/dev/sumeet/ChatAttention/ZapZap"
ZAPZAP_INTERFACE = "dev.sumeet.ChatAttention1"
INTERFACE = "com.canonical.Unity.LauncherEntry"
MATCH = f"type='signal',interface='{INTERFACE}',member='Update',arg0='application://teams-for-linux.desktop'"
_NATIVE_BUS = None


@dataclass(frozen=True)
class Sample:
    count: int | None = None
    attention: bool | None = None
    source: str = "unavailable"
    at: float = 0.0
    owner: tuple | None = None
    native_update_at: float | None = None

    def __post_init__(self):
        if self.count is not None:
            if type(self.count) is not int or not 0 <= self.count <= 9999:
                raise ValueError("invalid badge count")
            if self.attention is not (self.count > 0):
                raise ValueError("inconsistent count and attention")
        if self.attention is not None and type(self.attention) is not bool:
            raise ValueError("invalid attention state")
        if not math.isfinite(self.at) or self.at < 0:
            raise ValueError("invalid observation time")
        if self.native_update_at is not None and (
                type(self.native_update_at) not in (int, float)
                or not math.isfinite(self.native_update_at) or not 0 <= self.native_update_at <= self.at):
            raise ValueError("invalid native update time")


def render(samples, now, ttl=60):
    """The displayed sum is a lower bound when any provider is incomplete."""
    details = {}
    total = 0
    unknown = dot = False
    for app in APPS:
        sample = samples.get(app, Sample())
        stale = sample.attention is not None and not 0 <= now - sample.at < ttl
        state = "stale" if stale else "unknown" if sample.attention is None else "attention" if sample.attention else "clear"
        count = None if stale else sample.count
        attention = None if stale else sample.attention
        unknown |= attention is None
        dot |= attention is True and count is None
        total += count or 0
        details[app] = {"state": state, "count": count, "attention": attention, "source": sample.source}
    if total:
        badge = str(total) + ("+" if unknown or dot else "") + (" ?" if unknown else "")
    elif dot:
        badge = "•" + (" ?" if unknown else "")
    else:
        badge = "?" if unknown else "0"
    lines = ["App attention badges — not a total of unread messages"]
    for app, item in details.items():
        value = str(item["count"]) if item["count"] is not None else "unread activity (no count)" if item["attention"] else item["state"]
        lines.append(f"{LABELS[app]}: {value}")
    if unknown or dot:
        lines.append("Incomplete: + is a lower bound; ? means unavailable or stale.")
    return {"text": f"💬 {badge}", "tooltip": "\n".join(lines),
            "class": "attention" if total or dot else "unknown" if unknown else "clear",
            "complete": not (unknown or dot), "apps": details}


def command_json(argv, deadline=None):
    """No raw command output/errors enter the badge or diagnostic transcript."""
    try:
        timeout = 2 if deadline is None else min(2, deadline - time.monotonic())
        if timeout <= 0:
            return None
        result = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=True)
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def bus_call(service, path, interface, member, signature='', args=(), deadline=None):
    if _NATIVE_BUS is not None:
        data = _NATIVE_BUS.call(service, path, interface, member, signature, args, deadline)
        return {"data": data} if data is not None else None
    argv = ["busctl", "--user", "--auto-start=no", "--timeout=1", "--json=short", "call",
            service, path, interface, member]
    if signature:
        argv += [signature, *args]
    return command_json(argv, deadline)


def bus_property(service, path, interface, prop, deadline=None):
    if _NATIVE_BUS is not None:
        values = _NATIVE_BUS.call(service, path, "org.freedesktop.DBus.Properties", "Get", "ss",
                                  (interface, prop), deadline)
        return values[0] if values is not None and len(values) == 1 else None
    result = command_json(["busctl", "--user", "--auto-start=no", "--timeout=1", "--json=short",
                           "get-property", service, path, interface, prop], deadline)
    return result.get("data") if isinstance(result, dict) else None


def sender_pid(sender, deadline=None):
    if not isinstance(sender, str) or not re.fullmatch(r":\d+\.\d+", sender):
        return None
    result = bus_call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "GetConnectionUnixProcessID", "s", (sender,), deadline)
    data = result.get("data") if isinstance(result, dict) else None
    return data[0] if isinstance(data, list) and len(data) == 1 and type(data[0]) is int else None


def process_identity(pid):
    try:
        path = Path(f"/proc/{pid}")
        if path.stat().st_uid != os.getuid():
            return None
        # Field 22, after the parenthesized command; avoid PID-reuse cache hits.
        start = path.joinpath("stat").read_text().rsplit(")", 1)[1].split()[19]
        return pid, start
    except (OSError, IndexError):
        return None


def windows(deadline=None):
    data = command_json(["hyprctl", "clients", "-j"], deadline)
    return data if isinstance(data, list) else []


def owners(clients, app):
    return {identity for client in clients
            if CLASSES.get(str(client.get("class", "")).lower()) == app
            and type(client.get("pid")) is int
            and (identity := process_identity(client["pid"])) is not None}


def slack_tooltip(value, now, owner):
    # These fixed English strings are from installed Slack 4.49.89. Unknown
    # translations/formats remain unknown; never display arbitrary tooltip text.
    if value == "No unread messages":
        return Sample(0, False, "Slack native tray tooltip", now, owner)
    if value == "You have unread messages":
        return Sample(None, True, "Slack native tray tooltip", now, owner)
    match = re.fullmatch(r"You have ([1-9][0-9]{0,3}) notifications?", value)
    if match:
        return Sample(int(match[1]), True, "Slack native tray tooltip", now, owner)
    return Sample(source="Slack badge unavailable or unrecognized")


def probe_slack(clients, now, deadline=None):
    current = owners(clients, "slack")
    if not current:
        return Sample(source="Slack has no verifiable mapped window")
    items = bus_property("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                         "org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems", deadline)
    if isinstance(items, list):
        found = []
        for item in items:
            if deadline is not None and time.monotonic() >= deadline:
                break
            if not isinstance(item, str) or "/" not in item:
                continue
            service, tail = item.split("/", 1)
            if not re.fullmatch(r":\d+\.\d+", service):
                continue
            path = "/" + tail
            # Check process ownership before reading any app properties. No
            # notification service, app menus or unrelated tray tooltips queried.
            identity = process_identity(sender_pid(service, deadline))
            if identity not in current:
                continue
            app_id = bus_property(service, path, "org.kde.StatusNotifierItem", "Id", deadline)
            if not isinstance(app_id, str):
                continue
            if (app_id.lower() not in ("slack", "slack-client")
                    and not re.fullmatch(r"Slack_status_icon_[1-9][0-9]{0,8}", app_id)):
                continue
            found.append(Sample(source="Slack native tray badge unavailable"))
            tip = bus_property(service, path, "org.kde.StatusNotifierItem", "ToolTip", deadline)
            observed_at = time.monotonic()
            if process_identity(identity[0]) != identity:
                continue
            if isinstance(tip, list) and len(tip) == 4:
                parsed = [slack_tooltip(text, observed_at, identity) for text in tip[2:]
                          if isinstance(text, str)]
                known = [sample for sample in parsed if sample.attention is not None]
                if known and len({(sample.count, sample.attention) for sample in known}) == 1:
                    found[-1] = known[0]
        if len(found) == 1:
            return found[0]
    return Sample(source="Slack does not expose a recognized tray badge here")


def zapzap_snapshot(value, now, owner):
    if not isinstance(value, dict) or set(value) != {"version", "count", "observed_at"}:
        return Sample(source="ZapZap badge snapshot unavailable")
    count, at = value["count"], value["observed_at"]
    if type(value["version"]) is not int or value["version"] != 1:
        return Sample(source="ZapZap badge schema unsupported")
    if type(count) is not int or not 0 <= count <= 9999:
        return Sample(source="ZapZap has not observed every enabled account")
    if type(at) not in (int, float) or not math.isfinite(at) or not 0 <= at <= now:
        return Sample(source="ZapZap badge timestamp unavailable")
    # A successful synchronous read is a fresh observation of the app's current
    # badge. The last native update can be old simply because nothing changed.
    # Preserve its age separately; never refresh a failed/unavailable source.
    return Sample(count, count > 0, "ZapZap native aggregate snapshot", now, owner, at)


def probe_zapzap(clients, deadline=None):
    current = owners(clients, "whatsapp")
    if not current:
        return None
    result = bus_call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                      "GetNameOwner", "s", (ZAPZAP_SERVICE,), deadline)
    data = result.get("data") if isinstance(result, dict) else None
    if not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], str):
        return None  # Existing unmodified app: permit the legacy dot fallback.
    service = data[0]
    owner = process_identity(sender_pid(service, deadline))
    if owner is None or owner not in current:
        return Sample(source="ZapZap badge owner unavailable")
    # Call the verified unique owner, not a name that might change mid-query.
    result = bus_call(service, ZAPZAP_PATH, ZAPZAP_INTERFACE, "Snapshot", deadline=deadline)
    data = result.get("data") if isinstance(result, dict) else None
    if (not isinstance(data, list) or len(data) != 1 or not isinstance(data[0], str)
            or len(data[0]) > 1024 or process_identity(owner[0]) != owner):
        return Sample(source="ZapZap badge snapshot unavailable")
    try:
        return zapzap_snapshot(json.loads(data[0]), time.monotonic(), owner)
    except (ValueError, TypeError):
        return Sample(source="ZapZap badge snapshot unavailable")


def teams_tooltip(value, now, owner):
    # Patched native tooltip publishes (0) only after an explicit count update.
    # The constructor's plain title remains unknown, not a guessed zero.
    match = re.fullmatch(r"Microsoft Teams \((0|[1-9][0-9]{0,3})\)", value)
    if match:
        count = int(match[1])
        return Sample(count, count > 0, "Teams native tray tooltip", now, owner)
    return Sample(source="Teams native tray has no explicit numeric badge")


def probe_teams(clients, now, deadline=None):
    current = owners(clients, "teams")
    if not current:
        return Sample(source="Teams has no verifiable mapped window")
    items = bus_property("org.kde.StatusNotifierWatcher", "/StatusNotifierWatcher",
                         "org.kde.StatusNotifierWatcher", "RegisteredStatusNotifierItems", deadline)
    found = []
    for item in items if isinstance(items, list) else []:
        if deadline is not None and time.monotonic() >= deadline:
            break
        if not isinstance(item, str) or "/" not in item:
            continue
        service, tail = item.split("/", 1)
        if not re.fullmatch(r":\d+\.\d+", service):
            continue
        owner = process_identity(sender_pid(service, deadline))
        if owner is None or owner not in current:
            continue
        path = "/" + tail
        app_id = bus_property(service, path, "org.kde.StatusNotifierItem", "Id", deadline)
        if not isinstance(app_id, str) or not re.fullmatch(r"teams-for-linux_status_icon_[1-9][0-9]{0,8}", app_id):
            continue
        # Count verified candidates even if their tooltip fails: a readable
        # item plus an unreadable duplicate is still an ambiguous provider set.
        found.append(Sample(source="Teams native tray has no explicit numeric badge"))
        tip = bus_property(service, path, "org.kde.StatusNotifierItem", "ToolTip", deadline)
        observed_at = time.monotonic()
        if process_identity(owner[0]) != owner:
            continue
        if isinstance(tip, list) and len(tip) == 4:
            parsed = [teams_tooltip(text, observed_at, owner) for text in tip[2:] if isinstance(text, str)]
            known = [sample for sample in parsed if sample.attention is not None]
            if known and len({sample.count for sample in known}) == 1:
                found[-1] = known[0]
    if len(found) == 1:
        return found[0]
    return Sample(source="Teams native numeric badge unavailable or ambiguous")


def probe(clients, now, deadline=None):
    result = {"slack": probe_slack(clients, now, deadline),
              "teams": probe_teams(clients, now, deadline)}
    native = probe_zapzap(clients, deadline)
    if native is not None:
        result["whatsapp"] = native
        return result
    whatsapps = [c for c in clients if CLASSES.get(str(c.get("class", "")).lower()) == "whatsapp"]
    # Our installed hook publishes only a dot. An unmarked title is deliberately
    # NOT evidence of a healthy synchronized zero (offline/login states exist).
    if len(whatsapps) == 1 and whatsapps[0].get("title") == "WhatsApp (*)":
        identity = process_identity(whatsapps[0].get("pid"))
        result["whatsapp"] = Sample(None, True, "Existing ZapZap title marker", now, identity) if identity else Sample()
    else:
        result["whatsapp"] = Sample(source="ZapZap has no exported numeric/verified clear badge")
    return result


def teams_event(message):
    """Accept only numeric Teams badge fields; discard other traffic/properties."""
    if not isinstance(message, dict) or any(message.get(k) != v for k, v in
            {"type": "signal", "interface": INTERFACE, "member": "Update"}.items()):
        return None
    payload = message.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "sa{sv}":
        return None
    data = payload.get("data")
    if not isinstance(data, list) or len(data) != 2 or data[0] != "application://teams-for-linux.desktop" or not isinstance(data[1], dict):
        return None
    count, visible = data[1].get("count"), data[1].get("count-visible")
    if not isinstance(count, dict) or not isinstance(visible, dict):
        return None
    number = count.get("data")
    if count.get("type") not in ("i", "u", "x", "t") or type(number) is not int or not 0 <= number <= 9999:
        return None
    if visible.get("type") != "b" or type(visible.get("data")) is not bool or visible["data"] != (number > 0):
        return None
    return number


def accept_teams(message, clients, now, deadline=None):
    count = teams_event(message)
    if count is None:
        return None
    # busctl stamps messages before our potentially blocking probes. Retain
    # that age rather than turning queued old events into fresh observations.
    stamp = message.get("timestamp-realtime")
    if type(stamp) is not int or stamp <= 0:
        return None
    age = time.time() - stamp / 1_000_000
    if age < 0 or age > now:
        return None
    owner = process_identity(sender_pid(message.get("sender"), deadline))
    if owner is None or owner not in owners(clients, "teams"):
        return None
    return Sample(count, count > 0, "Teams native LauncherEntry event", now - age, owner)


def emit(samples, ttl):
    print(json.dumps(render(samples, time.monotonic(), ttl)), flush=True)


def start_monitor():
    return subprocess.Popen(["busctl", "--user", "--json=short", f"--match={MATCH}", "monitor"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)


def watch(seconds, ttl):
    # Bounded passive subscription. Never own a desktop service or emit a signal.
    monitor = start_monitor()
    selector = selectors.DefaultSelector()
    selector.register(monitor.stdout, selectors.EVENT_READ)
    end = time.monotonic() + seconds
    teams = Sample(source="No verified Teams badge event observed")
    latest_by_owner = {}
    buffer = b""
    dropping = False
    try:
        emit({"teams": teams}, ttl)
        while time.monotonic() < end:
            clients = windows(end)
            samples = probe(clients, time.monotonic(), end)
            if time.monotonic() >= end:
                break
            live_owners = owners(clients, "teams")
            # A transient compositor query failure must not forget which old
            # events were superseded. Retain the watermark for the PID lifetime.
            latest_by_owner = {owner: at for owner, at in latest_by_owner.items()
                               if process_identity(owner[0]) == owner}
            if teams.owner is not None and teams.owner not in live_owners:
                teams = Sample(source="Teams badge owner unavailable")
            native = samples["teams"]
            if native.attention is not None and native.owner is not None:
                latest_by_owner[native.owner] = max(native.at, latest_by_owner.get(native.owner, -1))
                if teams.owner == native.owner and teams.at < native.at:
                    teams = Sample(source="Teams event superseded by newer native snapshot")
            if native.attention is None:
                samples["teams"] = teams
            if monitor.poll() is not None:
                # A failed event subscription cannot invalidate an independent
                # current native snapshot. Stop watching, but keep its evidence.
                emit(samples, ttl)
                return 1
            emit(samples, ttl)
            for key, _mask in selector.select(timeout=min(1, max(0, end - time.monotonic()))):
                chunk = os.read(key.fd, 65536)
                lines = (buffer + chunk).split(b"\n")
                buffer = lines.pop()
                for line in lines:
                    if time.monotonic() >= end:
                        break
                    if dropping:
                        dropping = False
                        continue
                    if len(line) > 65536:
                        continue
                    try:
                        sample = accept_teams(json.loads(line), clients, time.monotonic(), end)
                        if sample is not None:
                            if sample.at < latest_by_owner.get(sample.owner, -1):
                                continue  # Never retain a rejected old event as fallback.
                            latest_by_owner[sample.owner] = sample.at
                            teams = sample
                            if samples["teams"].attention is None or sample.at >= samples["teams"].at:
                                samples["teams"] = teams
                                emit(samples, ttl)
                    except (TypeError, ValueError, UnicodeError):
                        pass
                if len(buffer) > 65536:
                    buffer = b""
                    dropping = True
        return 0
    finally:
        selector.close()
        monitor.terminate()
        try:
            monitor.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            monitor.kill()
            monitor.wait()
        monitor.stdout.close()


def open_native_bus():
    from native_bus import ReadOnlyBus
    return ReadOnlyBus()


def waybar_snapshot(ttl):
    global _NATIVE_BUS
    deadline = time.monotonic() + 2
    try:
        _NATIVE_BUS = open_native_bus()
        result = render(probe(windows(deadline), time.monotonic(), deadline), time.monotonic(), ttl)
    except Exception:
        result = render({app: Sample(source="Native badge bus unavailable") for app in APPS}, time.monotonic(), ttl)
    finally:
        if _NATIVE_BUS is not None:
            try:
                _NATIVE_BUS.close()
            except Exception:
                pass
        _NATIVE_BUS = None
    result["text"] = result["text"].removeprefix("💬 ")
    result["tooltip"] = "\n".join(["Chat attention", *result["tooltip"].splitlines()[1:],
                                     "Native app badges, not individual messages."])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--demo", action="store_true", help="synthetic counts only; no desktop access")
    modes.add_argument("--snapshot", action="store_true", help="read-only native badge probe")
    modes.add_argument("--waybar", action="store_true", help="bounded current snapshot for the live bar")
    modes.add_argument("--watch", type=int, metavar="SECONDS", help="passive Teams badge probe, 1–60 seconds")
    parser.add_argument("--ttl", type=int, default=60, help="observation freshness limit, 1–300 seconds")
    args = parser.parse_args()
    if not 1 <= args.ttl <= 300 or (args.watch is not None and not 1 <= args.watch <= 60):
        parser.error("ttl must be 1–300 and watch must be 1–60 seconds")
    now = time.monotonic()
    if args.demo:
        emit({app: Sample(count, count > 0, "SYNTHETIC DEMO", now)
              for app, count in zip(APPS, (3, 2, 1))}, args.ttl)
    elif args.snapshot:
        emit(probe(windows(), now), args.ttl)
    elif args.waybar:
        print(json.dumps(waybar_snapshot(args.ttl)), flush=True)
    else:
        return watch(args.watch, args.ttl)
    return 0


if __name__ == "__main__":
    sys.exit(main())
