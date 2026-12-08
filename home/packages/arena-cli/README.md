# Are.na CLI

Official https://github.com/aredotna/cli, version 0.12.0, pinned revision
`63441ef27f7296434bf7f2cccb7532bee68d6b84`, with upstream's package-lock.json.
No MCP adapter or runtime npm install. No license grant is present in this
snapshot, so Nix metadata treats it as unfree rather than guessing a license.

Local integration changes:
- OAuth opens via `project-workspace-exec pi-browser open --headed --manual
  --persistent URL`. Launch diagnostics remain visible, failures reject promptly,
  and the loopback listener is closed. No automatic browser attachment.
- Disable development `.env` loading from arbitrary working directories. Explicit
  process environment overrides remain supported; do not point authenticated
  requests at an untrusted `ARENA_API_URL` or `ARENA_AUTHORIZE_URL`.
- Honor `XDG_CONFIG_HOME` (fallback `~/.config`) and create the `arena` directory
  with mode 0700. Upstream creates `config.json` with mode 0600. Credentials are
  mutable private runtime state, never Nix inputs or Git files.

## Use

`arena --help`, `arena search --help`, `arena --json channel contents SLUG`.
For human use, `arena` alone opens the upstream interactive TUI. Pi uses explicit
commands and `--json` rather than a TUI. `arena --version` reports the pinned version;
updates go through Nix, not `arena update` or npm.

## Authentication

Run `arena login` from a Project Object terminal. It opens the shared persistent
agent browser on the invoking workspace. The upstream OAuth flow uses PKCE/state,
IPv4 loopback and a five-minute deadline. It requests **write** scope, not a
read-only token. Review the consent screen; no account mutation is authorized
merely by signing in. Do not supply tokens on command lines or inspect the saved
config, callbacks, browser credential fields or vault. No token appears in normal
login output. After success, verify with `arena --json whoami` (GET only).

An occupied shared browser profile or failed workspace routing is a blocker, not
permission to restart another session or switch profiles. While the human signs
in, stop browser actions and observation. Resume only after explicit handback.
`pi-browser connect` is needed only if task-authorized browser inspection is
actually required afterward; CLI reads do not need browser automation. The browser
callback success page precedes token exchange, so confirm the CLI's result too.
`arena logout` clears local auth but is not server-side revocation.

## Verification

Nix build runs upstream TypeScript checking and all upstream tests with VCR replay
(no live account), plus the managed integration test: development-env isolation,
XDG credential permissions, synthetic OAuth/token exchange, manual persistent
workspace launch arguments, and missing/failing launcher handling. Installed-binary
checks run help/version, JSON errors and fake local GET-only API requests with and
without dummy XDG credentials. No test opens a visible browser or real account.
