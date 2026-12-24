# FashionCraft

Managed installation of the official MIT-licensed Linux x86-64 release, pinned to
0.2.9 with a fixed download hash. Package: `home/packages/fashioncraft/default.nix`;
Home Manager inclusion: `home/sumeet.nix`. Machine Backlog TASK-1 owns installation.

The application menu contains **FashionCraft**. `fashioncraft` opens the editor;
`fashioncraft-cli` provides the agent interface. Update the Nix package to upgrade;
do not use the application's mutable self-updater. This is early-alpha software.

## Pi control

No built-in AI provider, API key or paid subscription is configured by this package.
The CLI exposes the tools over newline-delimited JSON-RPC MCP on stdin/stdout.
Pi can invoke this CLI through its shell tool; native Pi tool registration is not
installed or required for that basic route.

- `fashioncraft-cli tools`: JSON tool schemas.
- `fashioncraft-cli mcp --headless`: isolated CPU-backed project, without a window.
- `fashioncraft-cli mcp`: forwards calls to the open window, after enabling
  **Settings → AI agents → Let AI agents use FashionCraft**. Off by default;
  loopback transport uses a private per-session connection token. Do not log it.
- Headless edits do not automatically appear in the GUI. Save a project and open it
  there, or use the live-window connection for shared visible editing.
- Default agent exports go to `~/Documents/FashionCraft`; a headless session can
  instead specify `--documents DIRECTORY`.

Verification:

```sh
python tests/fashioncraft-smoke.py "$(command -v fashioncraft-cli)"
private-x11-run bash -c 'timeout 15s fashioncraft > /tmp/work/fashioncraft.log 2>&1; test "$?" = 124'
```

The GUI smoke test uses an isolated X11 session, not the live desktop. It verifies
startup, not garment quality or accelerated rendering. The MCP smoke test verifies
initialization, discovery and reading the bundled mannequin in a fresh project;
it does not establish visible-window control or a finished cardigan workflow.

Upstream: [release](https://github.com/opopina/fashioncraft/releases/tag/v0.2.9),
[agent documentation](https://github.com/opopina/fashioncraft/blob/v0.2.9/docs/agents.md).
