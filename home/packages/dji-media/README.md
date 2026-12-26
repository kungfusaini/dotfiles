# DJI Media — agent-first, first slice

Owning record: **Arcane Codex / DJI TASK-7** (not Machine / Storage TASK-7).

The Pi `dji_media` tool and installed `dji-media` CLI share a local SQLite catalogue across
chats. No dashboard, persistent camera service or background scan. Merely loading the
extension does not contact the camera, read media, or mount Portal.

## What works

- `status`: local catalogue location and asset count; does not probe the camera.
- `list` / `search`: imported filenames, additive tags and notes. Literal case-insensitive
  words (all terms must match), paginated with `limit` / `offset` / `next_offset`. Bounded
  summaries show the first 10 tags and 240 note characters. Use `get`, `asset_id` for full
  metadata. Not visual or semantic search.
- `import_local`, `path`: copy one explicitly approved MP4/MOV/JPG/JPEG/DNG source.
- `tag`, `asset_id`, `tags`, optional `note`: additive local tags and replacement note.
  Preserve existing notes unless replacement is intended. At most 100 tags per asset.
  Does not touch camera favourites.
- `camera_list`: a bounded headless session to the previously paired **Nano**, fresh media
  list, opaque source IDs, size/date/duration where reported, coverage/partial caveats.
- `camera_import`, `source_id`: fresh listing to revalidate the chosen source, then copy
  one original. The default budget is **512 MiB per file**, adjustable with `max_bytes`
  only after agreeing a larger import. A **2 GiB free-space reserve** is enforced.

Example user requests: “Import this local clip and tag it hiking”, “Find footage tagged
river”, “List footage on the Nano”, then “Import that selected clip”. An agent must obtain
permission before camera access/imports; a tool parameter is not itself consent.

## CLI and storage contract

Send one JSON object on stdin. One JSON response is emitted on stdout; nonzero exit means
failure. No shell interpolation or credentials in tool arguments. For example:

```sh
printf '%s' '{"action":"status"}' | dji-media
printf '%s' '{"action":"search","query":"hiking river"}' | dji-media
```

- Catalogue: `$XDG_DATA_HOME/dji-media/catalogue.sqlite3` (normally
  `~/.local/share/dji-media/catalogue.sqlite3`), private permissions.
- Originals: `~/Videos/DJI/<SHA256>/<original-basename>`; no overwrite by filename.
- Duplicate detection uses the downloaded/copied bytes' SHA256, not equal filename or size.
- A copy's byte count must equal the source size, then its local SHA256 is read back.
  Local source size/mtime/ctime must also remain stable before a copy is published.
  **The camera provides no trusted remote checksum: this does not prove remote hash equality.**
- Whole-file import first slice: no resumable transfers yet. Failures clean only the current
  task-owned partial; retry explicitly. A process/machine crash can leave an unindexed original
  or `.incoming` partial; neither is automatically deleted by a later run.
- Concurrent writers use an advisory operation lock; SQLite transactions protect metadata.
- Missing/corrupt existing catalogue copies fail rather than being overwritten or marked as
  healthy duplicates. Search `present` reports presence only, not fresh integrity verification.
- Source originals remain untouched. No removal, recording, camera settings changes, cloud
  upload, transcription, frame extraction or AI analysis exists in this slice.
- The database is intentionally local: **never place SQLite on `~/portal`**. Portal transfers
  and storage cleanup proposals are future work, not hidden side effects of importing.

`--state` and `--library` are CLI-only overrides for isolated fixtures/recovery. Pi uses the
fixed user defaults. Keep these on local storage. There is no dependency on the source checkout.

## Camera transport and lifecycle

Reuse the MIT [osmo-client](https://github.com/luisreysan/osmo-client) revision
`96cff353fb2ea582ed2e9835b183a82aeecf430b` used by the earlier preview experiment:
`camlink` BLE/datalink/media and `client.app.App` media pagination. Python dependencies are
Nix-pinned. **No web server, decoder thread, live-view request or video watchdog is started.**
The upstream native preview-conversion crash (DJI TASK-6) is not declared fixed.

Uses the last previously paired Nano from the existing private `osmo-pc/cameras.json`.
No new-camera pairing/setup, shared-network mode or USB mounting is implemented. Camera
operations necessarily connect over Bluetooth, wake its Wi-Fi, and temporarily enter media
mode. Leave Mimo disconnected. A powered camera may still request dock confirmation.

On ordinary laptop Wi-Fi, camera commands fail before BLE activity unless
`allow_wifi_switch=true` is explicitly supplied **after approval of temporary connectivity
interruption**. Only an existing camera NetworkManager profile is activated; passwords are
not passed to nmcli or logged. No new profile or camera network configuration is created.
The previous connection is restored and checked in cleanup; failures are reported for attention.
A local lock prevents this backend's sessions overlapping, but cannot police Mimo or the old
preview client: do not run them concurrently.

Camera sessions close after each operation, including listing; there is no auto-reconnect.
SIGTERM/agent cancellation requests cooperative cleanup. Do not forcibly kill a live operation
as routine cancellation: verify the original Wi-Fi if cleanup is interrupted. Network reads
have timeouts. A tool operation has a five-minute soft deadline. No background polling.
Upstream messages/packet dumps are suppressed to keep device/network identifiers and secrets
out of agent transcripts. Filenames and notes returned to the model are untrusted data.

## Verification and limits

`python3 -B -m unittest discover -s home/packages/dji-media -p 'test_*.py' -v`
checks local import, content deduplication, tag/search persistence, collision safety, size/space
checks, cancellation, locking and mocked headless camera lifecycle/cleanup. The Nix package
also checks pinned upstream API imports. `tests/pi-dji-media.test.mjs` checks Pi registration,
argument-safe subprocess transport, error handling and cancellation without models/devices.
`tests/pi-dji-media-sdk.test.mjs` additionally exercises the actual Pi resource loader and
installed backend against isolated synthetic files, including persistence across extension
reloads. Set `PI_DJI_SDK` to Pi's `dist/index.js`, `PI_DJI_PACKAGE` to the built package;
optionally set `PI_DJI_EXTENSION` to the deployed extension. It never calls a model or camera.
Actual device listing/import needs separate live evidence; mocks are not hardware verification.

Portal's existing operating guide remains `docs/portal.md` in this repository. Do not infer
an independent backup, encryption at rest or offline queue from the Portal mount.
