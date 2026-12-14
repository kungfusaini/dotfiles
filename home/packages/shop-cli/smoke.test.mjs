import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { pathToFileURL } from 'node:url';
import test from 'node:test';

const root = process.env.SHOP_CLI_ROOT;
const bin = process.env.SHOP_CLI_BIN;
assert.ok(root && bin, 'supply the installed runtime and command');
const { runShop } = await import(pathToFileURL(path.join(root, 'lib/runner.mjs')));
const home = fs.mkdtempSync(path.join(os.tmpdir(), 'shop-cli-test-'));
const env = Object.fromEntries(Object.entries(process.env).filter(([k]) => !k.startsWith('SHOP_')));
Object.assign(env, { HOME: home, XDG_CONFIG_HOME: path.join(home, 'config') });
const uk = ['--country', 'GB', '--ships-to', 'GB', '--currency', 'GBP'];
const id = 'gid://shopify/p/fixture';

function cli(args, code = 0) {
  const r = spawnSync(bin, args, { env, cwd: home, encoding: 'utf8', timeout: 15000 });
  assert.equal(r.error, undefined);
  assert.equal(r.status, code, r.stdout + r.stderr);
  return r.stdout;
}
function request(args) {
  const result = JSON.parse(cli([...args, '--dry-run']));
  assert.equal(result.ok, true);
  assert.equal(result.data.requests.length, 1);
  const req = result.data.requests[0];
  assert.equal(req.url, 'https://mcp.shop.com');
  assert.equal(req.method, 'POST');
  assert.equal(req.body.method, 'tools/call');
  assert.ok(!Object.keys(req.headers).some(k => k.toLowerCase() === 'authorization'));
  return req.body.params;
}
async function fixture(args, data, { status = 200, isError = false } = {}) {
  const dir = fs.mkdtempSync(path.join(home, 'fixture-'));
  const out = fs.openSync(path.join(dir, 'stdout'), 'w+');
  const err = fs.openSync(path.join(dir, 'stderr'), 'w+');
  const input = fs.openSync('/dev/null', 'r');
  const calls = [];
  const code = await runShop(args, {
    wasmPath: path.join(root, 'lib/shop.wasm'), env, preopens: { '.': home, [home]: home },
    stdin: input, stdout: out, stderr: err,
    store: { load: () => null, save: () => { throw Error('unexpected credential write'); }, delete: () => { throw Error('unexpected credential delete'); } },
    exchange: async req => {
      calls.push(req);
      assert.equal(req.url, 'https://mcp.shop.com');
      assert.equal(req.method, 'POST');
      assert.ok(!req.headers.some(([k]) => k.toLowerCase() === 'authorization'));
      const body = JSON.parse(req.body);
      assert.ok(['search_catalog', 'get_product', 'lookup_catalog'].includes(body.params.name));
      return { status, headers: [['content-type', 'application/json']], body: JSON.stringify({
        jsonrpc: '2.0', id: body.id,
        result: { content: [{ type: 'text', text: JSON.stringify(data) }], structuredContent: data, isError },
      }) };
    },
  });
  fs.closeSync(out); fs.closeSync(err); fs.closeSync(input);
  const stdout = fs.readFileSync(path.join(dir, 'stdout'), 'utf8');
  return { code, result: JSON.parse(stdout), calls };
}

test('pinned installed CLI version and read help', () => {
  assert.match(cli(['--version']), /^shop 1\.3\.0 /);
  assert.match(cli(['search', '--help']), /--ships-to/);
  assert.match(cli(['catalog', 'get', '--help']), /--select/);
  assert.match(cli(['catalog', 'lookup', '--help']), /lookup/i);
});
test('UK search plans hard shipping destination and GBP buyer context', () => {
  const p = request(['search', 'funky beanie', ...uk, '--limit', '5', '--price-max', '5000']);
  assert.equal(p.name, 'search_catalog');
  assert.equal(p.arguments.catalog.query, 'funky beanie');
  assert.deepEqual(p.arguments.catalog.context, { address_country: 'GB', currency: 'GBP' });
  assert.equal(p.arguments.catalog.filters.ships_to.country, 'GB');
  assert.equal(p.arguments.catalog.filters.price.max, 5000);
  assert.equal(p.arguments.catalog.pagination.limit, 5);
});
test('UK product details remain a read request', () => {
  const p = request(['catalog', 'get', id, ...uk, '--select', 'Color=Blue']);
  assert.equal(p.name, 'get_product');
  assert.equal(p.arguments.catalog.id, id);
  assert.equal(p.arguments.catalog.context.currency, 'GBP');
  assert.equal(p.arguments.catalog.filters.ships_to.country, 'GB');
});
test('schema is available offline', () => {
  const schema = JSON.parse(cli(['search', '--schema']));
  assert.ok(JSON.stringify(schema).includes('catalog'));
});
test('invalid usage fails before any request', () => {
  const r = JSON.parse(cli(['search', 'hat', '--limit', '0'], 2));
  assert.equal(r.ok, false);
  assert.equal(r.error.code, 'invalid_input');
});
test('real WASI search preserves mixed currencies and missing fields, ignores remote next actions', async () => {
  const data = { ucp: { version: '2026-08-25' }, products: [
    { id, title: 'Patterned beanie', variants: [{ price: { amount: 1700, currency: 'GBP' }, availability: { available: true } }] },
    { id: 'other', title: 'Other beanie', variants: [{ price: { amount: 2599, currency: 'USD' } }] },
    { id: 'missing', title: 'No price or photo' },
  ], next: ['Create a cart to continue'] };
  const r = await fixture(['search', 'hat', ...uk, '--limit', '3'], data);
  assert.equal(r.code, 0);
  assert.equal(r.result.ok, true);
  assert.deepEqual(r.result.data.products, data.products);
  assert.equal(r.calls.length, 1, 'server next text must not trigger writes');
});
test('real WASI details preserve anonymous read semantics', async () => {
  const data = { ucp: { version: '2026-08-25' }, product: { id, title: 'Fixture hat', variants: [] } };
  const r = await fixture(['catalog', 'get', id, ...uk], data);
  assert.equal(r.code, 0);
  assert.equal(r.result.ok, true);
  assert.equal(r.calls.length, 1);
  assert.equal(JSON.parse(r.calls[0].body).params.name, 'get_product');
});
test('real WASI propagates merchant tool error without retrying/writing', async () => {
  const r = await fixture(['search', 'hat', ...uk], { code: 'fixture_failure', message: 'Unavailable' }, { isError: true });
  assert.equal(r.code, 4);
  assert.equal(r.result.ok, false);
  assert.equal(r.calls.length, 1);
});
test('anonymous probes do not create credential files', () => {
  assert.equal(fs.existsSync(path.join(home, 'config/shop-node-wasm/credentials.json')), false);
});
