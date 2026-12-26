// Real Pi loader/tool execution, isolated local fixtures only. No model or device access.
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import test from 'node:test';

test('actual Pi loader executes installed backend import/tag/search across reloads', {
  skip: !process.env.PI_DJI_SDK || !process.env.PI_DJI_PACKAGE,
}, async () => {
  const sdk = await import(pathToFileURL(resolve(process.env.PI_DJI_SDK)).href);
  const root = mkdtempSync(join(tmpdir(), 'dji-sdk-fixture-'));
  const oldHome = process.env.HOME, oldData = process.env.XDG_DATA_HOME;
  try {
    process.env.HOME = root;
    process.env.XDG_DATA_HOME = join(root, 'data');
    const source = process.env.PI_DJI_EXTENSION || resolve('home/config/pi/extensions/dji-media.ts');
    const extension = join(root, 'dji-media.ts');
    writeFileSync(extension, readFileSync(source, 'utf8').replaceAll('@djiMedia@', process.env.PI_DJI_PACKAGE));
    const loaded = await sdk.discoverAndLoadExtensions([extension], root, join(root, 'agent'));
    assert.deepEqual(loaded.errors, []);
    assert.equal(loaded.extensions.length, 1);
    const tool = loaded.extensions[0].tools.get('dji_media').definition;
    const call = async (params) => JSON.parse((await tool.execute('fixture', params, undefined, undefined, { cwd: root })).content[0].text);
    assert.equal((await call({ action: 'status' })).assets, 0);
    const path = join(root, 'fixture original.MP4');
    writeFileSync(path, 'synthetic media payload; no user footage');
    const first = await call({ action: 'import_local', path });
    assert.equal(readFileSync(first.asset.path, 'utf8'), readFileSync(path, 'utf8'));
    assert.equal((await call({ action: 'import_local', path })).duplicate, true);
    await call({ action: 'tag', asset_id: first.asset.id, tags: ['旅行'], note: 'synthetic fixture' });
    const reloaded = await sdk.discoverAndLoadExtensions([extension], root, join(root, 'agent'));
    assert.deepEqual(reloaded.errors, []);
    const result = await reloaded.extensions[0].tools.get('dji_media').definition.execute(
      'fixture', { action: 'search', query: '旅行' }, undefined, undefined, { cwd: root });
    assert.equal(JSON.parse(result.content[0].text).total, 1);
    assert.equal((await call({ action: 'get', asset_id: first.asset.id })).tags[0], '旅行');
    assert.equal((await call({ action: 'status' })).camera_connected, false);
    await assert.rejects(call({ action: 'camera_import' }), /requires source_id/);
  } finally {
    if (oldHome === undefined) delete process.env.HOME; else process.env.HOME = oldHome;
    if (oldData === undefined) delete process.env.XDG_DATA_HOME; else process.env.XDG_DATA_HOME = oldData;
    rmSync(root, { recursive: true, force: true });
  }
});
