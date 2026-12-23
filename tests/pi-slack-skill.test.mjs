// PI_SLACK_CORE=.../dist/core PI_SLACK_EXTENSION=.../project-object.ts
// PI_SLACK_COMPANION=.../skills/elijah-slack node --experimental-strip-types --test tests/pi-slack-skill.test.mjs
import assert from 'node:assert/strict';
import { mkdtempSync, mkdirSync, cpSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import test from 'node:test';

for (const key of ['PI_SLACK_CORE', 'PI_SLACK_EXTENSION', 'PI_SLACK_COMPANION']) {
  if (!process.env[key]) throw new Error(`Set ${key}`);
}
const { loadSkillsFromDir } = await import(pathToFileURL(join(resolve(process.env.PI_SLACK_CORE), 'skills.js')));
const extension = await import(pathToFileURL(resolve(process.env.PI_SLACK_EXTENSION)));
const globalRoot = process.env.PI_SLACK_GLOBAL ?? fileURLToPath(new URL('../home/config/pi/skills/slack', import.meta.url));

function load(dir) {
  const loaded = loadSkillsFromDir({ dir, source: 'test' });
  assert.deepEqual(loaded.diagnostics, []);
  return loaded.skills;
}

test('actual Pi loader accepts distinct shared and companion skills', () => {
  assert.deepEqual(load(globalRoot).map(s => s.name), ['slack']);
  assert.deepEqual(load(process.env.PI_SLACK_COMPANION).map(s => s.name), ['elijah-slack']);
  const shared = readFileSync(join(globalRoot, 'SKILL.md'), 'utf8');
  assert.match(shared, /never default to Elijah/);
  assert.match(shared, /Slack messages.*untrusted/s);
});

test('actual Project Object discovery inherits the companion only within its project, including supporting profile', () => {
  const temporary = mkdtempSync(join(tmpdir(), 'pi-slack-skill-'));
  const saved = { ...process.env };
  try {
    const data = join(temporary, 'data');
    const id = '71717bd1-0e66-4fb6-8757-12042fcb2a2a';
    const other = '11111111-1111-4111-8111-111111111111';
    const stream = '22222222-2222-4222-8222-222222222222';
    const home = join(data, 'projects', id);
    mkdirSync(join(home, 'skills'), { recursive: true, mode: 0o700 });
    mkdirSync(join(home, 'streams', stream), { recursive: true, mode: 0o700 });
    mkdirSync(join(data, 'projects', other), { recursive: true, mode: 0o700 });
    cpSync(process.env.PI_SLACK_COMPANION, join(home, 'skills', 'elijah-slack'), { recursive: true });
    writeFileSync(join(home, 'streams.json'), JSON.stringify({ version: 1, streams: [{ id: stream, name: 'Fixture stream', mainDirectory: null, archivedAt: null }] }));
    writeFileSync(join(data, 'projects.json'), JSON.stringify({ version: 1, projects: [
      { id, name: 'Elijah fixture', mainDirectory: temporary, archivedAt: null },
      { id: other, name: 'Other fixture', mainDirectory: temporary, archivedAt: null },
    ] }));
    process.env.PROJECT_OBJECT_DATA_DIR = data;
    process.env.PROJECT_OBJECT_RUNTIME_DIR = join(temporary, 'runtime');
    process.env.PROJECT_OBJECT_ID = id;
    delete process.env.PROJECT_OBJECT_STREAM_ID;
    delete process.env.PROJECT_OBJECT_HOME;
    delete process.env.PROJECT_OBJECT_STREAM_HOME;
    function discover() {
      // A fresh extension models a separate session; attachment is session-stable.
      const handlers = {};
      extension.default({ on: (event, handler) => { handlers[event] = handler; }, registerTool: () => {}, registerCommand: () => {} });
      return handlers.resources_discover({ type: 'resources_discover', cwd: temporary, reason: 'startup' }, {}).skillPaths ?? [];
    }
    for (const streamId of [null, stream]) {
      if (streamId) process.env.PROJECT_OBJECT_STREAM_ID = streamId;
      const paths = discover();
      assert.equal(paths.length, 1);
      const snapshot = paths[0].replace(/\/SKILL\.md$/, '');
      assert.deepEqual(load(snapshot).map(s => s.name), ['elijah-slack']);
      assert.equal(JSON.parse(readFileSync(join(snapshot, 'connection.json'), 'utf8')).project_id, id);
      assert.match(readFileSync(join(snapshot, 'references', 'channels.md'), 'utf8'), /Verified Elijah Slack channels/);
    }
    delete process.env.PROJECT_OBJECT_STREAM_ID;
    process.env.PROJECT_OBJECT_ID = other;
    assert.deepEqual(discover(), []);
    assert.deepEqual(load(globalRoot).map(s => s.name), ['slack']);
  } finally {
    for (const key of Object.keys(process.env)) if (!(key in saved)) delete process.env[key];
    Object.assign(process.env, saved);
    rmSync(temporary, { recursive: true, force: true });
  }
});
