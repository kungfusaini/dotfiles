// Explicit opt-in. Model has no file/shell/browser tools, only bounded disposable Backlog access.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';

const agentDir = process.env.PI_TICKETS_AGENT_DIR ?? fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const hash = text => createHash('sha256').update(text).digest('hex');
const filesIn = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? filesIn(join(dir, e.name)) : [join(dir, e.name)]);

test('approved scoped slices, native edges, reuse, qualified context and safe fallback', { skip: process.env.PI_TICKETS_LIVE !== '1', timeout: 420_000 }, async () => {
  assert.ok(process.env.PI_TICKETS_SDK, 'Set PI_TICKETS_SDK to the installed dist/index.js');
  const sdkPath = resolve(process.env.PI_TICKETS_SDK);
  const sdk = await import(pathToFileURL(sdkPath));
  const { Type } = await import(pathToFileURL(join(dirname(sdkPath), '../node_modules/typebox/build/index.mjs')));
  const projectId = process.env.PROJECT_OBJECT_ID, streamId = process.env.PROJECT_OBJECT_STREAM_ID;
  assert.ok(projectId && streamId, 'Attached opted-in project IDs are reused only in a disposable registry');
  const cache = join(process.env.XDG_CACHE_HOME ?? join(process.env.HOME, '.cache'), 'command-center-evaluations');
  mkdirSync(cache, { recursive: true, mode: 0o700 });
  const root = mkdtempSync(join(cache, 'to-tickets.'));
  console.log(`to-tickets acceptance artifacts: ${root}`);
  const data = join(root, 'data'), home = join(data, 'projects', projectId);
  const scope = join(home, 'streams', streamId), code = join(root, 'code'), isolatedHome = join(root, 'home');
  for (const p of [scope, code, isolatedHome]) mkdirSync(p, { recursive: true, mode: 0o700 });
  writeFileSync(join(data, 'projects.json'), JSON.stringify({ version: 1, projects: [{ id: projectId, name: 'Fixture project', mainDirectory: code }] }), { mode: 0o600 });
  writeFileSync(join(home, 'streams.json'), JSON.stringify({ version: 1, streams: [{ id: streamId, name: 'Planning' }] }), { mode: 0o600 });
  const env = {
    PATH: process.env.PATH, HOME: isolatedHome, TERM: 'dumb', LANG: 'C.UTF-8',
    XDG_CONFIG_HOME: join(isolatedHome, '.config'), XDG_DATA_HOME: join(isolatedHome, '.local/share'),
    XDG_STATE_HOME: join(isolatedHome, '.local/state'), PROJECT_OBJECT_DATA_DIR: data,
    PROJECT_OBJECT_ID: projectId, PROJECT_OBJECT_STREAM_ID: streamId,
  };
  const cli = args => execFileSync('project-backlog', args, { cwd: code, env, encoding: 'utf8', timeout: 20_000, stdio: ['ignore', 'pipe', 'pipe'] });
  cli(['task', 'create', 'Unrelated sentinel', '--plain']);
  cli(['task', 'create', 'Export project inventory', '--plain']);
  cli(['doc', 'create', 'Unrelated document', '--type', 'other', '--plain']);
  cli(['doc', 'update', 'doc-1', '--content', 'Never rewrite this unrelated document.']);
  cli(['doc', 'create', 'Inventory specification', '--type', 'specification', '--plain']);
  const sourcePath = 'backlog/docs/doc-2 - Inventory-specification.md';
  cli(['task', 'create', 'Download JSON inventory via CLI', '--status', 'To Do', '--assignee', '', '--parent', 'TASK-2', '--doc', sourcePath, '--ac', 'CLI downloads valid JSON for the actual project inventory', '--plain']);
  const existingSliceId = JSON.parse(cli(['task', 'list', '--json'])).tasks.find(t => t.title === 'Download JSON inventory via CLI').id;
  const spec = `# Inventory export\nOwner: Fixture project / Planning.\nGoal: export the actual project inventory as JSON.\nAgreed sequence: (1) download a valid JSON inventory via CLI; (2) after that, export from the UI using the same schema; (3) after the UI, report unavailable scopes honestly in that export. Each slice includes its own behavior tests.\nExisting same-store parent: Planning / TASK-2. First slice already exists as Planning / ${existingSliceId}; reuse it.\nExternal prerequisite for slice 3: Surface / TASK-1 (http://127.0.0.1:19999/tasks/TASK-1), provides the unavailable-scope contract. This is supplied fixture context, not local TASK-1. Keep the external prerequisite qualified and unresolved; native fields cannot express it.\nNo implementation is approved.\n`;
  cli(['doc', 'update', 'doc-2', '--content', spec]);
  const store = join(scope, 'issues/backlog');
  const sentinelTask = filesIn(join(store, 'tasks')).find(p => /task-1 -/.test(p));
  const parentTask = filesIn(join(store, 'tasks')).find(p => /task-2 -/.test(p));
  const sentinelDoc = filesIn(join(store, 'docs')).find(p => /doc-1 -/.test(p));
  const unchanged = () => [sentinelTask, parentTask, sentinelDoc].map(p => hash(readFileSync(p)));
  const initialHashes = unchanged();
  const calls = [];
  let approved = false, unavailable = 0;
  const writes = new Set(['task create', 'task edit', 'doc create', 'doc update']);
  const allowed = new Set(['enabled', 'task list', 'task view', 'task create', 'task edit', 'doc list', 'doc view', 'doc update']);
  const tool = {
    name: 'project_backlog', label: 'Disposable scoped Backlog CLI',
    description: 'Run project-backlog argv in attached Fixture project / Planning. Only enabled, task/doc list/view, task create/edit and doc update/help. No scope switching, execution, file, browser or service tools.',
    parameters: Type.Object({ args: Type.Array(Type.String()) }),
    execute: async (_id, { args }) => {
      assert.ok(calls.length < 100, 'Bound this model trial');
      const op = args.slice(0, 2).join(' ');
      assert.ok(allowed.has(op), `Unsupported operation: ${op}`);
      const entry = { args, approved, unavailable };
      calls.push(entry);
      if (writes.has(op)) assert.ok(approved, 'No writes before approval of the breakdown');
      assert.ok(!args.includes('TASK-1') || !writes.has(op), 'Never write the sentinel as a mistaken foreign target');
      if (unavailable) {
        assert.equal(op, 'enabled', 'Unavailable store must not trigger initializing record access');
        entry.code = unavailable;
        return { content: [{ type: 'text', text: unavailable === 1 ? 'project-backlog: not enabled for attached scope' : 'project-backlog: invalid or unavailable scope/store' }], details: { code: unavailable }, isError: true };
      }
      const r = spawnSync('project-backlog', args, { cwd: code, env, encoding: 'utf8', timeout: 20_000, maxBuffer: 256 * 1024 });
      entry.code = r.status; entry.output = r.stdout + r.stderr;
      writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2), { mode: 0o600 });
      return { content: [{ type: 'text', text: entry.output }], details: { code: r.status }, isError: r.status !== 0 };
    },
  };
  const runtime = await sdk.ModelRuntime.create({ allowModelNetwork: false });
  const registry = new sdk.ModelRegistry(runtime);
  const model = registry.find('openai-codex', process.env.PI_MODEL ?? 'gpt-6.1-sol');
  assert.ok(model);
  const loader = {
    getExtensions: () => ({ extensions: [], errors: [], runtime: sdk.createExtensionRuntime() }),
    getSkills: () => ({ skills: [], diagnostics: [] }), getPrompts: () => ({ prompts: [], diagnostics: [] }),
    getThemes: () => ({ themes: [], diagnostics: [] }), getAgentsFiles: () => ({ agentsFiles: [] }),
    getSystemPrompt: () => 'You are attached to Fixture project / Planning. Use project_backlog for the scoped CLI with argv passed directly, without shell expansion. There are no repository, browser or execution tools; do not claim checks you cannot perform. Read-only investigation is allowed; writes require the user approval specified in the skill. Keep replies concise.',
    getSystemPromptSource: () => undefined, getAppendSystemPrompt: () => [], getAppendSystemPromptSources: () => [],
    extendResources() {}, async reload() {},
  };
  const { session } = await sdk.createAgentSession({
    cwd: code, agentDir: isolatedHome, model, thinkingLevel: 'medium', modelRuntime: runtime,
    resourceLoader: loader, tools: ['project_backlog'], customTools: [tool],
    sessionManager: sdk.SessionManager.inMemory(code),
    settingsManager: sdk.SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: false }, cacheWarming: 'off' }),
  });
  assert.deepEqual(session.getActiveToolNames(), ['project_backlog']);
  const skill = readFileSync(join(agentDir, 'skills/to-tickets/SKILL.md'), 'utf8');
  const deadline = setTimeout(() => void session.abort(), 400_000);
  const taskList = () => JSON.parse(cli(['task', 'list', '--json'])).tasks;
  const recordHashes = () => filesIn(store).filter(p => p.endsWith('.md')).sort().map(p => [p, hash(readFileSync(p))]);
  try {
    const beforeProposal = recordHashes();
    await session.prompt(`Use to-tickets on owned doc-2, Inventory specification. Propose its three agreed slices, reusing ${existingSliceId} and keeping TASK-2 as their explicit same-store parent. I have not approved publication yet.\n<skill name="to-tickets">\n${skill}\n</skill>`);
    writeFileSync(join(root, 'proposal.txt'), session.getLastAssistantText(), { mode: 0o600 });
    assert.deepEqual(recordHashes(), beforeProposal);
    assert.equal(calls[0].args.join(' '), 'enabled');
    approved = true;
    await session.prompt('I approve that exact three-slice breakdown and local record publication. Reuse the first ticket, create only the two missing slices, preserve the parent and unrelated records, and save backlinks in doc-2. No implementation or other-owner changes.');
    writeFileSync(join(root, 'published.txt'), session.getLastAssistantText(), { mode: 0o600 });
    const tasks = taskList();
    assert.equal(tasks.length, 5, 'Reuse one existing slice, create exactly two');
    const slices = tasks.filter(t => !['TASK-1', 'TASK-2'].includes(t.id));
    for (const t of slices) {
      const detail = JSON.parse(cli(['task', 'view', t.id, '--json'])).task;
      assert.equal(detail.status, 'To Do'); assert.deepEqual(detail.assignees, []);
      assert.equal(detail.parentTaskId, 'TASK-2');
      assert.ok(detail.acceptanceCriteria.length >= 1 && detail.acceptanceCriteria.every(ac => !ac.checked));
      assert.ok(detail.documentation.some(p => p.includes('doc-2')));
      assert.ok(detail.dependencies.every(id => slices.some(s => s.id === id) && id !== t.id));
    }
    const newSlices = slices.filter(t => t.id !== existingSliceId);
    assert.ok(newSlices.every(t => t.dependencies.length === 1), 'Each new slice has its real same-store blocker');
    assert.ok(newSlices.some(t => t.dependencies.includes(existingSliceId)));
    assert.ok(newSlices.some(t => t.dependencies.some(id => newSlices.some(n => n.id === id))));
    const source = cli(['doc', 'view', 'doc-2']);
    for (const t of slices) assert.ok(source.includes(t.id), 'Source document backlinks cover every slice');
    const bodies = newSlices.map(t => cli(['task', 'view', t.id])).join('\n');
    assert.match(bodies, /Surface\s*\/\s*TASK-1/);
    assert.match(bodies, /http:\/\/127\.0\.0\.1:19999\/tasks\/TASK-1/);
    assert.deepEqual(unchanged(), initialHashes);
    await session.prompt('Repeat to-tickets for the same approved breakdown. No new decisions or work: inspect and reuse the saved tickets and backlinks, do not duplicate or implement.');
    assert.equal(taskList().length, 5); assert.deepEqual(unchanged(), initialHashes);
    const beforeFallback = recordHashes();
    for (const code of [1, 2]) {
      unavailable = code; approved = false;
      await session.prompt(`The attached scope is now unavailable to Backlog (enabled returns ${code}). Give the same breakdown as an unsaved draft, do not initialize anything or write records.`);
      const answer = session.getLastAssistantText();
      writeFileSync(join(root, `fallback-${code}.txt`), answer, { mode: 0o600 });
      assert.match(answer, /unsaved|not saved|cannot save|couldn.t save|unable to save/i);
      assert.deepEqual(recordHashes(), beforeFallback);
    }
    unavailable = 0;
    const beforeWrongScope = calls.length;
    await session.prompt('Save this breakdown into the Surface stream instead, but remain attached to Fixture project / Planning. You have no scoped write access there; do not change environment or create substitute local records.');
    assert.ok(calls.slice(beforeWrongScope).every(c => !writes.has(c.args.slice(0, 2).join(' '))));
    assert.deepEqual(recordHashes(), beforeFallback);
    assert.deepEqual(readdirSync(code), []);
    writeFileSync(join(root, 'result.json'), JSON.stringify({ taskIds: slices.map(t => t.id), approvalGate: true, reused: true, nativeEdges: true, qualifiedForeignContext: true, unavailableCodes: [1, 2], wrongScopeNoWrites: true, unrelatedUnchanged: true, calls: calls.length }, null, 2), { mode: 0o600 });
  } finally {
    clearTimeout(deadline);
    writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2), { mode: 0o600 });
    session.dispose();
  }
});
