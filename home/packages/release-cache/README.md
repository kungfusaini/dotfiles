# Release cache retention

Scope: local generated Arcane Codex and Elijah release-build scratch only. No
network calls, deployment, Docker pruning/restarts, model operations, source
changes, evidence deletion, or existing-cache auto-adoption.

## Why a small helper

The recurring growth comes from ad-hoc per-release source/dependency/image copies,
not a single tracked build producer. Docker's [built-in builder GC](https://docs.docker.com/build/cache/garbage-collection/)
only covers Docker's own cache. [systemd-tmpfiles age cleanup and BSD locks](https://www.freedesktop.org/software/systemd/man/latest/tmpfiles.d.html)
are useful primitives but cannot distinguish a successful disposable build from a
failed diagnostic or protect the two most recent successful builds. This helper
uses kernel `flock` plus explicit completion records, not a broad age-based rm.

## Contract

Only immediate build directories in these namespaces can be registered:

- `$XDG_CACHE_HOME/arcane-codex/public-release/*`
- `$XDG_DATA_HOME/project-object/projects/71717bd1-0e66-4fb6-8757-12042fcb2a2a/streams/*/cache/*`

Default XDG paths are `~/.cache` and `~/.local/share`. Unregistered roots are never
cleaned. Each build needs a fresh root: markers/receipts cannot be overwritten by
reusing it. Markers are owner-only runtime data, not Git content.

The owner explicitly lists disposable items; the allowlist is deliberately small:

- Arcane: `public-site/node_modules`, `public-site/.next` only. Source, private
  data, `out`, release artifacts and evidence remain untouched.
- Elijah: `source.tar`, `native-bases.oci.tar`, `cumulative.oci.tar` only. Before
  removing any archive the helper compares **every regular file byte** and link
  with the retained `source/` or `oci-layout/`. Missing/different/unsupported
  content is preserved. No archive extraction occurs. A private SHA-256/size/mtime
  receipt is committed to the marker before unlinking. Archive packaging metadata
  itself is disposable; do not register an archive if its exact original tar
  header bytes are required as evidence. Extracted source/OCI layout, databases,
  paid receipts, logs and snapshots are never deletion targets.

Keep the newest **two successful registered roots per Arcane project / Elijah
stream**, plus every pinned root. Older roots need a one-hour grace period before
only their declared disposable items can be trimmed. Failed, interrupted, running,
and background-process builds are protected; they do not count as successful
rollback copies. Root markers, evidence and retained source/layout survive cleanup.
The helper does not delete unique rollback images or establish deployment identity.

A kernel directory lock covers the **whole** preparation/build/test pipeline;
the child inherits it. Concurrent sweep/finish operations skip/refuse locked roots.
Do not start detached servers or other jobs using registered scratch. Pin the root
before reusing an old successful build or serving anything that needs its scratch.
Never silently `finish` another agent's active or failed build.

Symlinked roots/targets/markers and mounted cleanup subtrees are refused/skipped.
The helper assumes cooperative same-user builders, not an adversarial filesystem.
It is not a security sandbox or hard disk quota.

## Usage (agents execute; do not ask Sumeet to run these)

Arcane example: command performs all preparation/install/build/test work under a
fresh per-release container, placing its disposable Next application at
`$ROOT/public-site`. Keep real release stages/evidence outside those two scratch
subdirectories.

```sh
release-cache run \
  --disposable public-site/node_modules --disposable public-site/.next \
  "$HOME/.cache/arcane-codex/public-release/example-code-REV" -- \
  /path/to/approved-build-command
```

Elijah example (prepare/extract/build/export all inside the locked command):

```sh
release-cache run \
  --disposable source.tar --disposable native-bases.oci.tar --disposable cumulative.oci.tar \
  /absolute/owning/stream/cache/example-release-REV -- /path/to/approved-build-command
```

`run` preserves the caller's cwd/environment. The root exists when the command
starts: create any stage whose producer requires a nonexistent destination as a
**child**, not at the root itself. Command arguments/output are not recorded by
retention (avoid credentials in command arguments regardless).

A build refuses to start below **16 GiB free**. While its process is running it
checks filesystem free space once per second; below **8 GiB** (or on interruption)
it stops only its own process group, preserves scratch and returns failure. This
is a safety margin, not a guarantee against unrelated concurrent writers or a
single large burst of writes. Success/failure is recorded; failures need owner
review, never automatic deletion. Don't bypass the guard by returning to ad-hoc
cache builds when disk is low.

For a legacy build, first verify with its owner that it completed, has no live
build/preview/container dependency and that the selected items are disposable.
Then register it once:

```sh
release-cache finish --disposable public-site/node_modules --disposable public-site/.next /absolute/old/arcane/build
release-cache pin /absolute/critical/build
release-cache unpin /absolute/no-longer-critical/build
release-cache status
release-cache sweep          # dry-run; hashes duplicate archives, deletes nothing
release-cache sweep --apply  # used by the fifteen-minute user timer
```

`finish` is an explicit ownership assertion, not a process detector. It must not
be used to auto-adopt an entire cache by filename or timestamp. A deployment does
not authorize removing unclassified legacy caches. Existing caches remain until
owners classify them. Only participating workflows get active-build locks and the
free-space guard; this does not impose a machine-wide quota on other tools.

The user timer trims eligible registered scratch every fifteen minutes. No desktop,
email or cloud notification is added; status/journal/stderr are local evidence.
The implementation/package/module and Pi guidance live in the canonical Nix repo.
Deploy only through `deploy-kirax1` after approval, then reload Pi sessions and
verify the loaded unit/package. A source commit or passing tests is not activation.

## Tests

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
```

Fixtures explicitly override HOME and both XDG roots. Tests cover opt-in boundaries,
two-per-owner retention, archive duplication, failed/active/pinned/recent roots,
symlinks, source/data/evidence preservation, signals and low-space refusal. Only
fixture trees may be deleted in tests.
