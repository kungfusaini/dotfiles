{ lib, buildNpmPackage, fetchFromGitHub, importNpmLock, python3 }:

buildNpmPackage (finalAttrs: {
  pname = "arena-cli";
  version = "0.12.0";
  src = fetchFromGitHub {
    owner = "aredotna";
    repo = "cli";
    rev = "63441ef27f7296434bf7f2cccb7532bee68d6b84";
    hash = "sha256-BtrytGTgUis24Re+cWjWwc+Vjpyge2zQln5yAzvmztc=";
  };
  # Nix's standard per-tarball fetcher avoids the npm cache prefetcher's
  # stalled reused HTTP/2 streams here; integrity comes from upstream's lock.
  npmDeps = importNpmLock { npmRoot = finalAttrs.src; };
  npmConfigHook = importNpmLock.npmConfigHook;
  npmFlags = [ "--ignore-scripts" ];
  postPatch = ''
    cp ${./oauth-open.ts} src/lib/oauth-open.ts
    # .env loading is a development convenience, not safe in arbitrary agent cwd.
    printf '%s\n' 'export function loadEnv(_dir?: string): void {}' > src/lib/env.ts
    substituteInPlace src/lib/oauth.ts \
      --replace-fail 'from "./open"' 'from "./oauth-open"' \
      --replace-fail 'server.listen(0, "127.0.0.1", () => {' 'server.listen(0, "127.0.0.1", async () => {' \
      --replace-fail '      openUrl(authUrl.toString());' '      try {
        await openUrl(authUrl.toString());
      } catch (error) {
        clearTimeout(timeout);
        server.close();
        reject(error);
      }'
    substituteInPlace src/lib/config.ts \
      --replace-fail 'join(homedir(), ".config", "arena")' 'join(process.env["XDG_CONFIG_HOME"] || join(homedir(), ".config"), "arena")' \
      --replace-fail 'mkdirSync(CONFIG_DIR, { recursive: true });' 'mkdirSync(CONFIG_DIR, { recursive: true, mode: 0o700 });'
    cp ${./integration.test.ts} src/lib/managed-integration.test.ts
  '';
  doCheck = true;
  checkPhase = ''
    runHook preCheck
    npm run typecheck
    ARENA_API_URL=https://staging-api.are.na ARENA_VCR_MODE=replay npm test
    runHook postCheck
  '';
  doInstallCheck = true;
  nativeInstallCheckInputs = [ python3 ];
  installCheckPhase = ''
    ${python3}/bin/python3 ${./smoke.py} "$out/bin/arena"
  '';
  postInstall = ''
    install -Dm644 ${./README.md} "$out/share/doc/arena-cli/README.md"
  '';
  meta = {
    description = "Official Are.na CLI with workspace-safe manual OAuth";
    homepage = "https://github.com/aredotna/cli";
    # Upstream snapshot has no license grant; do not assume an open-source license.
    license = lib.licenses.unfree;
    platforms = lib.platforms.linux;
    mainProgram = "arena";
  };
})
