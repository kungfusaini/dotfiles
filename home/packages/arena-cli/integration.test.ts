import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, mkdirSync, writeFileSync, readFileSync, statSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { createServer } from "node:http";
import { loadEnv } from "./env";
import { openUrl } from "./oauth-open";
import { performOAuthFlow } from "./oauth";

// Dummy auth only. No browser, desktop helper, account or real API is touched.
test("managed integration: env isolation, private XDG config, verified OAuth and launch failure", async () => {
  const root = mkdtempSync(join(tmpdir(), "arena-managed-"));
  const original = { ...process.env };
  const bin = join(root, "bin");
  mkdirSync(bin);
  const record = join(root, "launch.json");
  const helper = join(bin, "project-workspace-exec");
  const server = createServer(async (req, res) => {
    assert.equal(req.url, "/v3/oauth/token");
    assert.equal(req.method, "POST");
    let body = "";
    for await (const chunk of req) body += chunk;
    const data = JSON.parse(body);
    assert.equal(data.code, "dummy-code");
    assert.equal(data.grant_type, "authorization_code");
    assert.ok(data.code_verifier.length >= 43);
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({ access_token: "dummy-token", token_type: "bearer" }));
  });
  try {
    writeFileSync(join(root, ".env"), "ARENA_TOKEN=unsafe-cwd-token\nARENA_API_URL=https://invalid.example\n");
    delete process.env.ARENA_TOKEN;
    delete process.env.ARENA_API_URL;
    loadEnv(root);
    assert.equal(process.env.ARENA_TOKEN, undefined);
    assert.equal(process.env.ARENA_API_URL, undefined);

    process.env.XDG_CONFIG_HOME = join(root, "config");
    const { config } = await import("./config");
    config.setToken("dummy-local-token");
    assert.equal(config.getToken(), "dummy-local-token");
    assert.equal(config.getConfigPath(), join(root, "config/arena/config.json"));
    assert.equal(statSync(config.getConfigPath()).mode & 0o777, 0o600);
    assert.equal(statSync(join(root, "config/arena")).mode & 0o777, 0o700);
    config.clearToken();
    assert.equal(config.getToken(), undefined);

    process.env.PATH = bin;
    writeFileSync(helper, `#!${process.execPath}\nconst fs = require('fs');\nconst args = process.argv.slice(2);\nfs.writeFileSync(${JSON.stringify(record)}, JSON.stringify(args));\nconst u = new URL(args.at(-1));\nconst callback = new URL(u.searchParams.get('redirect_uri'));\ncallback.searchParams.set('code', 'dummy-code');\ncallback.searchParams.set('state', u.searchParams.get('state'));\nfetch(callback).then(r => { if (!r.ok) process.exit(1); }).catch(() => process.exit(1));\n`, { mode: 0o700 });
    await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
    const address = server.address() as { port: number };
    process.env.ARENA_API_URL = `http://127.0.0.1:${address.port}`;
    assert.equal(await performOAuthFlow("dummy-client"), "dummy-token");
    const args = JSON.parse(readFileSync(record, "utf8"));
    assert.deepEqual(args.slice(0, -1), ["pi-browser", "open", "--headed", "--manual", "--persistent"]);
    const auth = new URL(args.at(-1));
    assert.equal(auth.origin, "https://www.are.na");
    assert.equal(auth.searchParams.get("scope"), "write");
    assert.equal(auth.searchParams.get("code_challenge_method"), "S256");
    assert.ok(auth.searchParams.get("state")!.length >= 20);

    writeFileSync(helper, `#!${process.execPath}\nprocess.exit(7);\n`, { mode: 0o700 });
    await assert.rejects(performOAuthFlow("dummy-client"), /browser launch failed/);
    process.env.PATH = join(root, "missing");
    await assert.rejects(openUrl("https://www.are.na"), /ENOENT/);
  } finally {
    server.close();
    process.env = original;
    rmSync(root, { recursive: true, force: true });
  }
});
