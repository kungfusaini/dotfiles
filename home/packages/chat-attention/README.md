# Shared chat attention — isolated prototype

This is **not enabled** in Home Manager, Waybar or session startup. It changes
no notification policy, app configuration, window focus or read status. Do not
add it to the live bar until provider coverage and semantics are accepted.

## Run the immutable package

Build with the repository's pinned nixpkgs `callPackage` and its Hyprland package.
The build runs unit tests and a real **private D-Bus** synthetic signal test.
No graphical test or real app is started. The runtime uses the existing systemd
`busctl` rather than adding a D-Bus runtime library or account API dependency.
The existing repository test dependency `dbus-next` is used only as a synthetic
sender in the private-bus integration test. PyQt6 is also test-only here: a
QCoreApplication (no GUI or profile) proves the native ZapZap publisher and
prototype reader together on a private bus. ZapZap itself already includes Qt
D-Bus; its optional hook adds no runtime package dependency.

```
/path/to/package/bin/chat-attention-prototype --demo
/path/to/package/bin/chat-attention-prototype --snapshot
/path/to/package/bin/chat-attention-prototype --watch 10
```

- `--demo`: synthetic WhatsApp 3, Slack 2, Teams 1 → `💬 6`. No desktop access.
- `--snapshot`: reads compositor metadata and recognized Slack tray badge state.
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
localization or expired observation is unknown, not zero. TTL measures the age
of an observation, **not server connectivity or cross-device synchronization**.
Passive badge broadcasts do not supply an initial snapshot or heartbeat. A
quiet Teams badge therefore becomes stale after the TTL even if its last value
may remain correct. Queued events retain their busctl reception timestamp;
missing or future timestamps are rejected rather than inventing freshness. That's conservative on purpose, not a solved production
freshness protocol. No persistence/automatic reconnect is attempted by this
bounded prototype; a failed subscription produces unknown state and exits.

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
calling it, with no service activation. It uses the oldest account observation
rather than refreshing age at every query. It does not replace an existing
service owner. Registration/read failures remain unavailable.

Startup and newly enabled accounts are unknown until each enabled active page
has actually reported a native numeric count. Reload start, failed load,
renderer crash, page replacement and shutdown invalidate observations. Empty
or partially initialized account sets are not zero. An explicit native zero
can clear a previously observed badge; **this is an app badge value, not proof
of login, server connectivity or phone-read synchronization**. No heartbeat
pretends to refresh unchanged data; old observations still expire conservatively.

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
- Robust production initial state, disconnected/login detection and freshness.

Any live arrival/read checks need coordinated approval. Do not send messages,
mark conversations read, restart apps or expose private content as an automatic
test. Notification-centre choice and removal of the ordinary tray are separate
changes; neither is part of this prototype.

## Source evidence

- [ZapZap title parser](https://github.com/rafatosta/zapzap/blob/7.4.4/zapzap/features/browser/web/web_view.py)
- Canonical `home/config/hypr/zapzap-whatsapp-title/sitecustomize.py`
- Installed Slack `dist/main.bundle.cjs`, `getTrayStateFromUnreadsInfo`
- [Slack badge preferences](https://slack.com/help/articles/201355156-Configure-your-Slack-notifications)
- [Teams title observer](https://github.com/IsmaelMartinez/teams-for-linux/blob/v2.22.0/app/browser/tools/mutationTitle.js)
- [Teams Linux badge handler](https://github.com/IsmaelMartinez/teams-for-linux/blob/v2.22.0/app/index.js)
- [Teams badge semantics](https://support.microsoft.com/en-us/teams/notifications-settings/catch-up-with-and-manage-badge-count-activity-in-microsoft-teams)
