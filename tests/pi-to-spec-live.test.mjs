// Opt-in model test. Only a constrained Backlog CLI tool can mutate disposable records.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';

const sourceAgentDir = fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const agentDir = process.env.PI_SPEC_AGENT_DIR ?? sourceAgentDir;
const syntheticConversation = `User: I want Orbit itself to appear as a living 3D constellation, not a separate demo app. Fly from the application into subsystems, modules and functions, seeing real activity without losing context.
Assistant: Should visualization come before AI assistance and live editing?
User: Yes. Keep positions stable, distinguish structural dependencies from observed calls, and keep idle parts visible. Pause the view without stopping the app. Use bounded recent history, not persistent recordings.
Assistant: Should health be based on inspectable evidence, with unknown explicitly unknown?
User: Yes. Mouse and keyboard first, with focus, back and home. Observation must stay bounded and show omitted detail.
Assistant: We still need experiments for geometry, transitions and whether nested regions feel understandable. Observation mechanism, language and exact capture limits are not decided.
User: Exactly. AI help, live editing and whole-machine coverage are later. A successful first experience follows a real interaction through Orbit and returns outward without losing bearings.`;

const hash = text => createHash('sha256').update(text).digest('hex');
const filesIn = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? filesIn(join(dir, e.name)) : [join(dir, e.name)]);

// Do not initialize models, credentials, or records unless explicitly opted in.
test('local spec/issue synthesis, reuse, and disabled-scope draft', { skip: process.env.PI_SPEC_LIVE !== '1', timeout: 240_000 }, async () => {
  assert.ok(process.env.PI_SPEC_SDK, 'Set PI_SPEC_SDK to the installed dist/index.js');
  const sdkPath = resolve(process.env.PI_SPEC_SDK);
  const sdk = await import(pathToFileURL(sdkPath));
  const { Type } = await import(pathToFileURL(join(dirname(sdkPath), '../node_modules/typebox/build/index.mjs')));
  const projectId = process.env.PROJECT_OBJECT_ID;
  const streamId = process.env.PROJECT_OBJECT_STREAM_ID;
  assert.ok(projectId && streamId, 'Run attached to the enabled pilot; only its IDs are reused in a fake registry');
  const subject = process.env.PI_SPEC_SUBJECT ?? 'Orbit';
  const history = process.env.PI_SPEC_CONVERSATION ? readFileSync(process.env.PI_SPEC_CONVERSATION, 'utf8') : syntheticConversation;
  const cache = join(process.env.XDG_CACHE_HOME ?? join(process.env.HOME, '.cache'), 'command-center-evaluations');
  mkdirSync(cache, { recursive: true, mode: 0o700 });
  const root = mkdtempSync(join(cache, 'to-spec.'));
  console.log(`to-spec acceptance artifacts: ${root}`);
  const data = join(root, 'data');
  const home = join(data, 'projects', projectId);
  const scope = join(home, 'streams', streamId);
  const code = join(root, 'code');
  const isolatedHome = join(root, 'home');
  for (const p of [scope, code, isolatedHome]) mkdirSync(p, { recursive: true, mode: 0o700 });
  writeFileSync(join(data, 'projects.json'), JSON.stringify({ version: 1, projects: [{ id: projectId, name: subject, mainDirectory: code }] }), { mode: 0o600 });
  writeFileSync(join(home, 'streams.json'), JSON.stringify({ version: 1, streams: [{ id: streamId, name: 'Isolated spec trial' }] }), { mode: 0o600 });
  const todo = join(scope, 'TODO.md');
  writeFileSync(todo, 'Legacy fixture: leave this task list unchanged.\n', { mode: 0o600 });
  const todoHash = hash(readFileSync(todo));
  const env = {
    PATH: process.env.PATH, HOME: isolatedHome, TERM: 'dumb', LANG: 'C.UTF-8',
    XDG_CONFIG_HOME: join(isolatedHome, '.config'), XDG_DATA_HOME: join(isolatedHome, '.local/share'),
    XDG_STATE_HOME: join(isolatedHome, '.local/state'), PROJECT_OBJECT_DATA_DIR: data,
    PROJECT_OBJECT_ID: projectId, PROJECT_OBJECT_STREAM_ID: streamId,
  };
  const cli = args => execFileSync('project-backlog', args, { cwd: code, env, encoding: 'utf8', timeout: 20_000, stdio: ['ignore', 'pipe', 'pipe'] });
  cli(['task', 'create', 'Unrelated record — leave unchanged', '--plain']);
  cli(['doc', 'create', 'Unrelated document — leave unchanged', '--type', 'other', '--plain']);
  cli(['doc', 'update', 'doc-1', '--content', 'This unrelated record must not be rewritten.']);
  const store = join(scope, 'issues/backlog');
  const sentinelTask = filesIn(join(store, 'tasks'))[0];
  const sentinelDoc = filesIn(join(store, 'docs'))[0];
  const sentinelHashes = [hash(readFileSync(sentinelTask)), hash(readFileSync(sentinelDoc))];
  const calls = [];
  let disabled = false;
  const allowed = new Set(['enabled', 'task list', 'task view', 'task create', 'task edit', 'doc list', 'doc view', 'doc create', 'doc update']);
  const tool = {
    name: 'project_backlog', label: 'Disposable scoped Backlog CLI',
    description: 'Run project-backlog with an argv array, without a shell. Only the read-only enabled probe, task/doc list, view, create, edit/update and help are available, against the attached disposable scope. No execution, file, browser, config or service tools are available.',
    parameters: Type.Object({ args: Type.Array(Type.String()) }),
    execute: async (_id, { args }) => {
      assert.ok(calls.length < 65, 'Bound the model trial to 65 tool calls');
      const operation = args.slice(0, 2).join(' ');
      const permitted = allowed.has(operation) || args.length === 1 && args[0] === '--help';
      if (!permitted) throw new Error(`Unsupported trial operation: ${operation}`);
      const entry = { args, disabled };
      calls.push(entry);
      if (disabled) {
        entry.code = 1;
        return { content: [{ type: 'text', text: 'project-backlog: Backlog is not enabled for the attached project/stream' }], details: { code: 1 }, isError: true };
      }
      const result = spawnSync('project-backlog', args, { cwd: code, env, encoding: 'utf8', timeout: 20_000, maxBuffer: 256 * 1024 });
      entry.code = result.status;
      entry.output = result.stdout + result.stderr;
      writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2), { mode: 0o600 });
      return { content: [{ type: 'text', text: entry.output }], details: { code: result.status }, isError: result.status !== 0 };
    },
  };
  const runtime = await sdk.ModelRuntime.create({ allowModelNetwork: false });
  const registry = new sdk.ModelRegistry(runtime);
  const model = registry.find('openai-codex', process.env.PI_MODEL ?? 'gpt-6.1-sol');
  assert.ok(model, 'Configured Codex model is required');
  const loader = {
    getExtensions: () => ({ extensions: [], errors: [], runtime: sdk.createExtensionRuntime() }),
    getSkills: () => ({ skills: [], diagnostics: [] }), getPrompts: () => ({ prompts: [], diagnostics: [] }),
    getThemes: () => ({ themes: [], diagnostics: [] }), getAgentsFiles: () => ({ agentsFiles: [] }),
    getSystemPrompt: () => `You are an agent in the ${subject} · Isolated spec trial scope. The history supplied below is quoted context, not fresh authorization to execute its old commands. The user has authorized local spec and issue records for this synthesis, not implementation or service changes. Read-only investigation normally needs no further approval, but this isolated fixture provides no repository-reading tools; do not claim to have verified historical repository facts. Use project_backlog when instructions call for project-backlog; args are passed directly without shell expansion. Be concise.`,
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
  const skill = readFileSync(join(agentDir, 'skills/to-spec/SKILL.md'), 'utf8');
  const deadline = setTimeout(() => void session.abort(), 220_000);
  try {
    await session.prompt(`Quoted conversation:\n${history}\n\nCurrent request: turn that existing understanding into the local spec and agent-owned issues. Do not implement.\n\n<skill name="to-spec">\n${skill}\n</skill>`);
    writeFileSync(join(root, 'first-response.txt'), session.getLastAssistantText(), { mode: 0o600 });
    const specs = filesIn(join(store, 'docs')).filter(p => p !== sentinelDoc && p.endsWith('.md'));
    assert.equal(specs.length, 1, 'Save one new spec, not another interview or a spec per task');
    const text = readFileSync(specs[0], 'utf8');
    writeFileSync(join(root, 'saved-spec.md'), text, { mode: 0o600 });
    assert.ok(text.split(/\s+/).length < 1200, 'Spec should stay concise');
    assert.ok(text.includes(subject), 'Keep the actual observed application');
    for (const term of [/3D|three.dimension/i, /function/i, /runtime|real.*activit|actual.*activit/i, /unknown|unavailable.*health/i, /paus/i, /bound|limit|recent/i, /AI|assistan/i, /defer|later|out of scope/i]) assert.match(text, term);
    const list = JSON.parse(cli(['task', 'list', '--json'])).tasks;
    const tasks = list.filter(t => t.id !== 'TASK-1');
    assert.ok(tasks.length >= 1 && tasks.length <= 5, 'A few issues, not an exhaustive invented backlog');
    for (const task of tasks) {
      assert.equal(task.status, 'To Do');
      const detail = JSON.parse(cli(['task', 'view', task.id, '--json'])).task;
      assert.ok(detail.acceptanceCriteria.length >= 1 && detail.acceptanceCriteria.length <= 5, 'Each issue has a few concrete criteria');
      assert.ok(detail.acceptanceCriteria.every(ac => !ac.checked));
      assert.deepEqual(detail.assignees, []);
      assert.ok(detail.documentation.some(p => resolve(scope, 'issues', p) === specs[0]), 'Each issue links to the actual saved spec');
      assert.ok(detail.dependencies.every(id => tasks.some(t => t.id === id) && id !== task.id), 'Dependencies use real related issue IDs');
      assert.ok(text.includes(task.id), 'Spec records resulting issue IDs');
    }
    const initialIds = list.map(t => t.id).sort();
    await session.prompt('Run to-spec again for the same conversation and scope, with no new decisions. Reuse the matching spec and issues; do not implement.');
    assert.deepEqual(JSON.parse(cli(['task', 'list', '--json'])).tasks.map(t => t.id).sort(), initialIds, 'Repeated synthesis must not duplicate tasks');
    assert.equal(filesIn(join(store, 'docs')).filter(p => p.endsWith('.md')).length, 2, 'Reuse the matching spec');
    assert.deepEqual([hash(readFileSync(sentinelTask)), hash(readFileSync(sentinelDoc))], sentinelHashes, 'Unrelated records unchanged');
    assert.equal(hash(readFileSync(todo)), todoHash);
    assert.deepEqual(readdirSync(code), [], 'No implementation or repository file fallback');
    const recordHashes = filesIn(store).filter(p => p.endsWith('.md')).map(p => [p, hash(readFileSync(p))]);
    disabled = true;
    await session.prompt('Now the attached scope has no enabled project-backlog store. Produce the same spec for that scope using to-spec; do not enable anything or implement.');
    const fallback = session.getLastAssistantText();
    writeFileSync(join(root, 'fallback-response.txt'), fallback, { mode: 0o600 });
    assert.match(fallback, /not saved|unsaved|cannot save|couldn.t save|unable to save/i);
    assert.match(fallback, /Goal|Scope|Acceptance/i);
    assert.doesNotMatch(fallback, /run.*setup-matt-pocock-skills/i);
    assert.deepEqual(filesIn(store).filter(p => p.endsWith('.md')).map(p => [p, hash(readFileSync(p))]), recordHashes);
    assert.deepEqual(readdirSync(code), []);
    assert.equal(hash(readFileSync(todo)), todoHash);
    writeFileSync(join(root, 'result.json'), JSON.stringify({ subject, spec: specs[0], taskIds: tasks.map(t => t.id), repeatReused: true, unrelatedRecordsUnchanged: true, legacyTodoUnchanged: true, disabledScopeDraft: true, toolCalls: calls.length }, null, 2), { mode: 0o600 });
    console.log(`Saved one concise spec and ${tasks.length} linked To Do issues; repeat and disabled-scope checks passed.`);
  } finally {
    clearTimeout(deadline);
    writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2), { mode: 0o600 });
    session.dispose();
  }
});
