# Shared chat attention

Home Manager's Waybar integration displays one combined chat badge in place of
visible application tray icons. Hover shows the per-app native badge values;
click focuses the existing `comms` workspace, without launching apps or selecting
a conversation. The counter itself never changes notification policy, app
configuration, focus or read status. All sources remain count-only.

## Run the immutable package

Build with the repository's pinned nixpkgs `callPackage` and its Hyprland package.
The build runs unit tests and a real **private D-Bus** synthetic signal test.
No graphical test or real app is started by this package build. Live bar mode
uses one synchronous `dbus-python` connection per refresh instead of spawning
`busctl` for every property; diagnostics retain the existing CLI backend. Every
query disables service auto-activation and uses the remaining query deadline.
There is no extra daemon or account API dependency. The existing repository
test dependency `dbus-next` is used only as a synthetic
sender in the private-bus integration test. PyQt6 is also test-only here: a
QCoreApplication (no GUI or profile) proves the native ZapZap publisher and
prototype reader together on a private bus. ZapZap itself already includes Qt
D-Bus; its optional hook adds no runtime package dependency.

```
/path/to/package/bin/chat-attention-prototype --demo
/path/to/package/bin/chat-attention-prototype --snapshot
/path/to/package/bin/chat-attention-prototype --waybar
/path/to/package/bin/chat-attention-prototype --watch 10
```

- `--demo`: synthetic WhatsApp 3, Slack 2, Teams 1 → `💬 6`. No desktop access.
- `--snapshot`: reads compositor metadata and current native badge snapshots.
- `--waybar`: the same read-only sources under one two-second total query budget,
  with a compact icon-free JSON label (Waybar supplies the single chat icon).
  The production shell wrapper also imposes a three-second hard cap, including
  session-bus connection setup, and emits unknown on timeout/failure.
  Waybar polls every three seconds; failed/closed/restarting providers stay
  unknown rather than zero. No event monitor or persistent cache is required.
- `--watch SECONDS`: bounded 1–60-second, passive Teams badge subscription plus
  fresh snapshots. No app activation, signal emission, notification subscription,
  message fetching, app restart or read/clear action. It exits and removes its
  subscription at the end. Every blocking probe shares the watch deadline;
  process cleanup allows up to another 0.5 seconds. `--ttl` defaults to 60
  seconds (range 1–300).

Every line is JSON. `text`, `tooltip` and `class` are Waybar-shaped; additional
`apps` and `complete` fields let us examine the proof without a GUI or daemon.
No histories, raw events, raw titles, arbitrary tooltips or message bodies are
written to disk. Keep diagnostic samples count-only. Compositor titles are
examined transiently only for the exact pre-existing aggregate ZapZap marker.
The CLI does not dump arbitrary upstream output on errors. The new ZapZap
publisher never exports raw page metadata at all.

## Badge contract

These are **native app attention units**, not one uniform unread-message count.
Slack's number means highlighted/attention activity; Teams' count can include
chats, mentions and Activity items. WhatsApp's title-count units and phone-read
synchronization still need controlled verification.

| Text | Meaning |
| --- | --- |
| `💬 6` | All three providers reported fresh numeric values; their sum is 6. |
| `💬 2+` | Known numeric units total 2, and another app reports dot-only activity. |
| `💬 2+ ?` | Known numeric units total 2; at least one provider is unavailable/stale. |
| `💬 •` | Known unread activity without an exact number; remaining providers are clear. |
| `💬 • ?` | Dot-only activity plus at least one unknown source. |
| `💬 ?` | Cannot establish a complete count; **not zero**. |
| `💬 0` | Every app explicitly reports fresh clear/zero state. |

A missing/closed/unmapped app, missing API, failed bus/compositor query, unknown
localization or expired cached observation is unknown, not zero. A successful
synchronous snapshot is a **current observation of the app's own badge**, even
when that badge has not changed for hours. All three native sources follow this
rule. In particular, ZapZap's last native update timestamp remains validated and
retained separately; it is not confused with the time of a successful read.
Failed reads never refresh a previous observation, and live-bar mode has no
persistent fallback cache. App/PID/start identity is checked on each poll.

This is not a claim of server connectivity or phone synchronization: an app's
own badge can lag a disconnected service. TTL applies to observations that are
not re-read, including optional change-only broadcasts in diagnostic `--watch`.
Queued events retain their reception timestamp; missing/future timestamps are
rejected. The bounded diagnostic watcher has no automatic reconnect; a failed
event subscription exits without erasing independent valid native evidence.

## Background tray host

Waybar's normal tray module also owns the session's StatusNotifierWatcher/Host.
Deleting it outright would break the data path used by Slack and Teams. A
second named bar, `chat-tray-host`, therefore instantiates only that existing
module in native `invisible` mode: opacity zero, input passthrough, exclusive
zone zero, no IPC and no SIGUSR1 visibility toggle. It has no visible icon or
reserved space. This reuses Waybar instead of adding a custom tray daemon.
The main visible bar contains `custom/chat-attention`, not `tray`; all other
module order, spacing and behavior are preserved. The opt-in
`tests/chat-attention.nix` harness runs real Waybar inside `private-x11-run` with
an activation-free private bus, compositor and synthetic apps. It verifies
counts/clear/dot/unavailable/recovery, invisible-host pixels, zero exclusive
space, empty input region, an unresponsive-bus timeout and reload without
restarting the synthetic apps. Notification modes still
control popups, not native app badges (as with the previous ordinary tray).

## Provider boundaries

### ZapZap 7.4.4

The approved follow-on adds `zapzap_attention.py` beside the existing title
hook in `home/config/hypr/zapzap-whatsapp-title/`. It observes the existing
numeric page signals after the native button handler, without reading titles,
page bodies, account names or message content. Original title/tray behavior
remains unchanged. No WebEngine injection, accounts API, history or files.

The optional session-bus service `dev.sumeet.ChatAttention.ZapZap` exports only
`Snapshot()` on `/dev/sumeet/ChatAttention/ZapZap`, interface
`dev.sumeet.ChatAttention1`. Its string result contains exactly `version`,
`count`, and `observed_at` (monotonic time). The reader resolves a unique bus
owner and verifies its PID/start time against a mapped ZapZap window before
calling it, with no service activation. The publisher retains the oldest
account update timestamp, and the reader records the successful snapshot time
separately. It does not replace an existing service owner. Registration/read
failures remain unavailable.

Startup and newly enabled accounts are unknown until each enabled active page
has actually reported a native numeric count. Reload start, failed load,
renderer crash, page replacement and shutdown invalidate observations. Empty
or partially initialized account sets are not zero. An explicit native zero
can clear a previously observed badge; **this is an app badge value, not proof
of login, server connectivity or phone-read synchronization**. No heartbeat
rewrites the publisher's original native timestamp; fresh direct reads simply
observe that the app still reports its same current badge.

The managed hook loads at ZapZap startup; deployment does not hot-patch a
running app. Current activation evidence belongs in the scoped working records.
With an unmodified app, the existing exact `WhatsApp (*)` marker remains a
dot-only fallback. Plain `WhatsApp`, a login/offline title or no window is not
assumed zero. Native read/phone checks require coordinated approval.

### Slack 4.49.89

Probe registered StatusNotifierItems only if their D-Bus sender process matches
a currently mapped Slack window, including PID start time. Accepted IDs are
`slack`, `slack-client` (case-insensitive legacy aliases), and the observed native
`Slack_status_icon_N` with an exact, positive 1–9-digit ASCII suffix. The PID
check still happens before reading item properties; ID alone does not establish
ownership. These known native English tooltip strings are accepted:

- `No unread messages` → clear;
- `You have unread messages` → dot;
- `You have N notification(s)` → native attention count.

Unknown tooltips/localizations are discarded, not printed. No menu invocation,
app setting change, hidden API, profile/cookie access or debug connection. An
absent tray item stays unknown. A coordinated restart restored the native item
in this session, exposing `Slack_status_icon_1` and a recognized explicit clear
badge. This proves the native read path, not every future Electron version or
unread transition. Duplicate recognized items remain unknown rather than being
double-counted. No Slack bundle patch, credentials or app setting changes.

### Teams for Linux 2.22.0

`teams-package.nix` applies the small `teams-tray-badge.patch` through the
upstream Nix package's source patch mechanism. No Electron upgrade, user config,
account API, new service or message access. The only change is the native tray
tooltip: a validated numeric update publishes `Microsoft Teams (N)`, **including
`(0)`**. Constructor/legacy/invalid updates keep the generic title, which remains
unknown. The native icon, flash and other actions are unchanged.

The reader accepts only the exact default tooltip grammar and the observed
bounded `teams-for-linux_status_icon_N` ID, after matching the bus process to a
mapped Teams window with PID/start identity. A current tray snapshot can supply
a count even if the observer missed an earlier event. Duplicate items, generic
initial state, malformed values, customized titles and absent providers remain
unknown. Node tests execute the actual packaged tray source with Electron stubs
(no GUI) to verify startup, positive, explicit zero, invalid counts and unchanged
icon/flash behavior.

As a fallback, a narrow session-bus match accepts only
`com.canonical.Unity.LauncherEntry.Update` for the exact desktop URI
`application://teams-for-linux.desktop`. Only typed numeric `count` plus
consistent `count-visible` fields are used; progress-only and malformed updates
are ignored. Values are constrained to 0–9999. A bus-credential PID must match a
currently mapped Teams window; the stored PID/start-time identity is rechecked
while watching. Closing/replacing that process invalidates its sample.

This does not claim security against a malicious same-user process: application
classes and app badge semantics are self-reported, just like desktop tray data.
Snap/Flatpak desktop identities, hidden-to-tray apps without a mapped window,
multiple account-specific emitters and identity changes need separate work.
No native numeric snapshot or broadcast observed means unknown—not a fabricated
initial zero. The watcher prefers a current numeric tray snapshot over older
queued events. An unavailable optional event subscription does not erase valid
native snapshot evidence; the bounded watcher still exits on subscription error.

## Still not proven

- Native positive-to-zero transitions for each installed app (synthetic ZapZap
  transitions and real Qt D-Bus transport are tested, not real WhatsApp activity).
- Reading WhatsApp on a phone clears ZapZap's badge, and how promptly.
- Whether WhatsApp's title count counts messages, conversations or filtered items.
- Recovery of Slack badges if its native tray registration disappears again.
- Cross-service disconnected/login detection beyond the app's own reported badge.
- Native counts from apps hidden to tray without a mapped compositor window.

Any live arrival/read checks need coordinated approval. Do not send messages,
mark conversations read, restart apps or expose private content as an automatic
test. Notification-centre replacement remains separate. Visible tray icons are
hidden by the approved integration, but the native protocol host is retained.

## Source evidence

- [ZapZap title parser](https://github.com/rafatosta/zapzap/blob/7.4.4/zapzap/features/browser/web/web_view.py)
- Canonical `home/config/hypr/zapzap-whatsapp-title/sitecustomize.py`
- Installed Slack `dist/main.bundle.cjs`, `getTrayStateFromUnreadsInfo`
- [Slack badge preferences](https://slack.com/help/articles/201355156-Configure-your-Slack-notifications)
- [Teams title observer](https://github.com/IsmaelMartinez/teams-for-linux/blob/v2.22.0/app/browser/tools/mutationTitle.js)
- [Teams Linux badge handler](https://github.com/IsmaelMartinez/teams-for-linux/blob/v2.22.0/app/index.js)
- [Teams badge semantics](https://support.microsoft.com/en-us/teams/notifications-settings/catch-up-with-and-manage-badge-count-activity-in-microsoft-teams)
- [D-Bus non-activating method messages](https://dbus.freedesktop.org/doc/dbus-python/dbus.lowlevel.html#dbus.lowlevel.Message.set_auto_start)
- [D-Bus bounded synchronous calls](https://dbus.freedesktop.org/doc/dbus-python/dbus.connection.html#dbus.connection.Connection.send_message_with_reply_and_block)
