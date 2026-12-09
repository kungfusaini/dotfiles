# Codex picker (Super+E) and stream authoring

`Super+E` now opens `codex-picker`: a deliberately minimal, read-only native
picker with the project picker's dimensions, colours and navigation. It projects
the current private website sidebar (`previewNavigation.ts`): Home, Spaces
(Matrix / Atelier / Fieldnotes), Collections (Library / Jukebox / Cinema), optional
Topics, and existing Stream pages. This is not the older persisted-page tree.
Titles/associations and topic presence come from the same owner-only private
catalog used by the website, reloaded whenever the picker opens. No checkout,
worktree, browser, preview server, project or stream is required to use it.

- `j` / `k` or arrows move (wrapping); `gg` / `G` jump to first / last.
- `Tab` toggles the selected group; `Shift+Tab` toggles all groups.
- `/` or clicking search enters search; arrows or `Ctrl+j/k` navigate results.
- `Escape` clears/exits search, then closes the picker.
- **Enter, keypad Enter, row activation and double-click intentionally do nothing.**

No tooltips, agent statuses, context panels, creation, opening or link-management
actions exist. Missing/corrupt data produces a non-actionable error/empty state;
there are no catalog writes or automatic repairs. Website navigation projection
changes must update `picker.load_navigation` and its contract tests together.

The explicit `arcane-authoring` command remains available, but is no longer the
Super+E target. In an active Arcane Codex stream it opens the actual private Codex reader alongside Neovim and Pi:

```text
┌─────────────────┬────────────────────┐
│ Neovim          │                    │
├─────────────────┤ Live Codex preview │
│ existing Pi     │                    │
└─────────────────┴────────────────────┘
```

Outside an Arcane Codex stream the explicit authoring command opens Dolphin. A damaged project registry also falls back to Dolphin for a hotkey invocation without guessing an authoring scope; explicit stream requests and a resolved Arcane scope with a damaged stream registry still fail closed. Resolution uses the workspace captured at keypress, not an agent's potentially unrelated environment. An approved agent handoff can target `arcane-authoring --stream UUID --no-focus`; it requires independently proven, unambiguous terminal ancestry and does not switch workspaces. The requested or inherited workspace environment value cannot substitute for that proof.

## Private entries

The existing private `arcane-private-mdx/v1` catalog gains an optional `streamEntries` map (`project-UUID/stream-UUID` → stable page UUID). Registration uses one flock, durable page publication before atomic catalog replacement, exact private catalog preimages, drift detection and deterministic UUIDs for interrupted-registration recovery. It is not a general concurrent editor lock: coordinate any other catalog writer. A missing or corrupt linked page fails closed, rather than replacing it with a blank page.

A unique exact title can adopt an existing page without modifying its prose, status, dates or other metadata. Ambiguous titles require an explicit existing ID:

```sh
arcane-authoring --stream STREAM_UUID --bind-page EXISTING_PAGE_UUID --no-focus
```

Once associated, the stable identity survives stream/page renames. New pages are empty private Draft notes with legacy project kind; no topic, collection, thematic placement, custom art, independent Project identity or authored opinion is invented. Their title initially comes from the stream. Nothing publishes. Modifying the catalog intentionally invalidates older hash-pinned public selections; this command never updates release-policy hashes.

Canonical content stays outside Git at `~/matrix/data/arcane-codex-notion/mdx-authoring`. The private Codex sidebar's Stream pages section links registered associations, including still-empty pages. It uses existing shared navigation components. Older stream code can read the extended catalog but needs the current core navigation commit to show this new sidebar section.

## Runtime ownership

The immutable Nix launcher uses the selected stream's Codex development checkout (falling back to the canonical Codex checkout only for non-Codex repositories/non-code streams). This **intentional development-only checkout dependency** enables component hot reload; it does not install mutable system configuration or run the launcher from a checkout.

An absent dependency tree is bootstrapped once with the existing lockfile and `npm ci`, under a checkout-specific lock. An incomplete existing tree is not deleted or replaced. No dependency upgrades occur. Every stream has an on-demand `arcane-authoring-preview@STREAM_UUID.service`, independent Next build directory and stable loopback origin (allocated from 44100–44299 under `~/.local/state/arcane-authoring/`). The service is supervised by user systemd, stops with the graphical session and does not adopt/restart another stream's dev server. Logs: `journalctl --user -u arcane-authoring-preview@STREAM_UUID.service`. Explicit stop: `systemctl --user stop arcane-authoring-preview@STREAM_UUID.service`.

Window records/launch locks live under `$XDG_RUNTIME_DIR/arcane-authoring/`, not source Git. Repeat use verifies exact compositor address, class and live process start time. Pi reuse additionally checks Project Object's live project/stream and Kitty activity records. If multiple valid Pi terminals exist, prefer the active or previously chosen one, otherwise the most recently updated valid stream terminal. Ambiguous shared Kitty-server ownership is not guessed. If none can be proved, launch a stream-scoped Pi terminal. New terminal and shared-profile browser launches use existing placement verification and exact, no-focus rules. Browser profiles, authenticated tabs and other windows are not inspected or closed.

The three requested windows are independently positioned floating panes using exact window addresses and the target monitor's scale/reserved area. Other windows are not resized, hidden or closed. A subsequent Super+E reapplies the layout, so moving/resizing the authoring panes manually is reversible. A moved-to-another-workspace, grouped or fullscreen pane causes an explicit error instead of dragging unrelated windows or silently changing their grouping. The launcher does not switch/focus another workspace. A normal shortcut invocation focuses Neovim only if the original workspace is still active; approved agent handoffs use `--no-focus`.

## Verification

The Nix check phase also runs `test_picker`: current website navigation projection,
optional Topics/Stream pages, identity/symlink/privacy failures, no private writes,
search, wrapping, group toggles and edge selection. `probe_picker.py` runs against
the installed library/Python/GTK environment inside `private-x11-run`, using only
synthetic data. It verifies actual GTK navigation, inert Enter/row activation,
no tooltips, scroll visibility, reload/error states, and Escape dismissal, and
saves a rendered picker image under the runner's retained artifact directory.

The package's Nix check phase runs `python -m unittest -v test_authoring`: private creation, idempotency, source preservation, concurrent first use, interrupted registration recovery, exact existing-page adoption, explicit binding, broken associations, symlink rejection, private permissions/backups, identity validation, damaged-registry Dolphin fallback, real workspace-verifier missing/ambiguous ancestry and environment restoration, fractional-scale/offset three-pane geometry, PID reuse, cross-workspace refusal, duplicate windows, stable ports and repeated/missing-pane reopening without duplicate Pi/browser launches. Actual Codex parser/sidebar and browser live-save checks live with the Codex source, not this package.
