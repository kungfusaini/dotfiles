import assert from 'node:assert/strict';
import { chmodSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import test from 'node:test';
import extension, { runBackend } from '../home/config/pi/extensions/dji-media.ts';

function fixture(source) {
  const root = mkdtempSync(join(tmpdir(), 'pi-dji-test-'));
  const executable = join(root, 'backend');
  writeFileSync(executable, `#!${process.execPath}\n${source}`);
  chmodSync(executable, 0o755);
  return { executable, close: () => rmSync(root, { recursive: true, force: true }) };
}

test('registers a headless tool without processes, listeners, commands or camera connections', () => {
  const tools = [];
  extension({ registerTool: (tool) => tools.push(tool) });
  assert.equal(tools.length, 1);
  assert.equal(tools[0].name, 'dji_media');
  assert.deepEqual(tools[0].parameters.required, ['action']);
  assert.equal(tools[0].parameters.additionalProperties, false);
  assert.ok(!tools[0].parameters.properties.action.enum.includes('delete'));
  assert.match(tools[0].description, /No browser/);
  assert.match(tools[0].description, /permission/);
});

test('passes JSON over stdin, not shell or command arguments', async () => {
  const f = fixture(`let raw=''; process.stdin.on('data', x => raw += x); process.stdin.on('end', () => {
    console.log(JSON.stringify({ok:true,result:{args:process.argv.slice(2),received:JSON.parse(raw)}}));
  });`);
  try {
    const request = { action: 'search', query: `hello ' " ; $(touch /never-created)` };
    const result = await runBackend(request, undefined, f.executable);
    assert.deepEqual(result.args, []);
    assert.deepEqual(result.received, request);
  } finally { f.close(); }
});

test('reports structured backend errors, never stderr protocol output', async () => {
  const f = fixture(`console.error('PRIVATE-SECRET'); console.log(JSON.stringify({ok:false,error:'budget exceeded'})); process.exitCode=1;`);
  try {
    await assert.rejects(runBackend({ action: 'status' }, undefined, f.executable), /budget exceeded/);
  } finally { f.close(); }
});

test('pre-aborted operations do not launch', async () => {
  const abort = new AbortController(); abort.abort();
  await assert.rejects(runBackend({}, abort.signal, '/must-not-run'), /before starting/);
});

test('cancellation waits for cooperative SIGTERM cleanup', async () => {
  const f = fixture(`process.on('SIGTERM', () => { setTimeout(() => process.exit(0), 40); });
    process.stdin.resume(); setInterval(() => {}, 1000);`);
  try {
    const abort = new AbortController();
    const result = runBackend({ action: 'status' }, abort.signal, f.executable);
    setTimeout(() => abort.abort(), 300);
    await assert.rejects(result, /Verify original Wi-Fi/);
  } finally { f.close(); }
});

test('invalid output and missing backend fail visibly', async () => {
  const f = fixture(`console.log('not JSON');`);
  try {
    await assert.rejects(runBackend({}, undefined, f.executable), /Invalid DJI/);
    await assert.rejects(runBackend({}, undefined, '/nonexistent/dji-media'), /Could not launch/);
  } finally { f.close(); }
});
