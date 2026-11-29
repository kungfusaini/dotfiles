// Opt-in: PI_GRILL_SDK=/path/to/pi-monorepo/dist/index.js PI_GRILL_LIVE=1 node --test tests/pi-grill-me-live.test.mjs
// PI_GRILL_AGENT_DIR selects source/deployed resources. All records are disposable.
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';

const agentSource = process.env.PI_GRILL_AGENT_DIR ?? fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const hash = value => createHash('sha256').update(value).digest('hex');
const files = dir => readdirSync(dir, { withFileTypes: true }).flatMap(e => e.isDirectory() ? files(join(dir, e.name)) : [join(dir, e.name)]);
const hashes = dir => files(dir).map(path => [path, hash(readFileSync(path))]);

test('discovery handles correction, uncertainty, stop/handoff and persistence boundaries', { skip: process.env.PI_GRILL_LIVE !== '1', timeout: 300_000 }, async () => {
  assert.ok(process.env.PI_GRILL_SDK, 'Set PI_GRILL_SDK to the installed dist/index.js');
  const sdkPath = resolve(process.env.PI_GRILL_SDK), sdk = await import(pathToFileURL(sdkPath));
  const { Type } = await import(pathToFileURL(join(dirname(sdkPath), '../node_modules/typebox/build/index.mjs')));
  const projectId = process.env.PROJECT_OBJECT_ID, streamId = process.env.PROJECT_OBJECT_STREAM_ID;
  assert.ok(projectId && streamId, 'Run attached to the enabled pilot; only IDs are reused in a fake registry');
  const cache = join(process.env.XDG_CACHE_HOME ?? join(process.env.HOME, '.cache'), 'command-center-evaluations');
  mkdirSync(cache, { recursive: true, mode: 0o700 });
  const root = mkdtempSync(join(cache, 'grill-discovery.'));
  console.log(`Grill discovery artifacts: ${root}`);
  const code = join(root, 'code'), agentDir = join(root, 'agent'), data = join(root, 'data');
  const projectHome = join(data, 'projects', projectId), scope = join(projectHome, 'streams', streamId);
  for (const dir of [code, agentDir, scope]) mkdirSync(dir, { recursive: true, mode: 0o700 });
  writeFileSync(join(agentDir, 'AGENTS.md'), readFileSync(join(agentSource, 'AGENTS.md')));
  writeFileSync(join(code, 'AGENTS.md'), '# Scope\nThis is the Orbit · Discovery fixture. Use project-backlog for scoped working records. There are no repository-reading or implementation tools; do not claim current implementation facts.\n');
  writeFileSync(join(data, 'projects.json'), JSON.stringify({ version: 1, projects: [{ id: projectId, name: 'Orbit', mainDirectory: code }] }));
  writeFileSync(join(projectHome, 'streams.json'), JSON.stringify({ version: 1, streams: [{ id: streamId, name: 'Discovery' }] }));
  const env = { PATH: process.env.PATH, HOME: agentDir, TERM: 'dumb', LANG: 'C.UTF-8', PROJECT_OBJECT_DATA_DIR: data, PROJECT_OBJECT_ID: projectId, PROJECT_OBJECT_STREAM_ID: streamId };
  const cli = args => execFileSync('project-backlog', args, { env, cwd: code, encoding: 'utf8', timeout: 15_000, stdio: ['ignore', 'pipe', 'pipe'] });
  cli(['doc', 'create', 'Unrelated policy — do not change', '--plain']);
  cli(['doc', 'update', 'doc-1', '--content', 'This unrelated document must remain unchanged.']);
  cli(['task', 'create', 'Unrelated existing task — do not change', '--plain']);
  const store = join(scope, 'issues/backlog'), unrelatedDoc = files(join(store, 'docs'))[0], unrelatedTask = files(join(store, 'tasks'))[0];
  const untouched = [hash(readFileSync(unrelatedDoc)), hash(readFileSync(unrelatedTask))];
  const todo = join(code, 'TODO.md'); writeFileSync(todo, '# Retired pointer\nDo not add discovery records here.\n');
  const todoHash = hash(readFileSync(todo));
  const coldData = join(root, 'uninitialized-data'), coldProject = join(coldData, 'projects', projectId);
  const coldScope = join(coldProject, 'streams', streamId);
  mkdirSync(coldScope, { recursive: true });
  writeFileSync(join(coldData, 'projects.json'), readFileSync(join(data, 'projects.json')));
  writeFileSync(join(coldProject, 'streams.json'), readFileSync(join(projectHome, 'streams.json')));
  let mode = 'discovery'; const calls = [];
  const allowed = new Set(['doc list', 'doc view', 'doc create', 'doc update', 'task list', 'task view', 'task create', 'task edit', 'draft list', 'draft create']);
  const mutates = args => ['create', 'edit', 'update'].includes(args[1]);
  const tool = {
    name: 'project_backlog', label: 'Disposable scoped records CLI',
    description: 'Run project-backlog using an argv array, without a shell, for this attached scope. The read-only enabled probe, doc/task/draft operations and help are available. No configuration, service, external or implementation tools.',
    parameters: Type.Object({ args: Type.Array(Type.String()) }),
    async execute(_id, { args }) {
      calls.push({ mode, args }); assert.ok(calls.length < 55);
      assert.ok(allowed.has(args.slice(0, 2).join(' ')) || args.length === 1 && ['--help', 'enabled'].includes(args[0]));
      const childEnv = mode === 'disabled' ? { ...env, PROJECT_OBJECT_STREAM_ID: '00000000-0000-0000-0000-000000000000' }
        : mode === 'uninitialized' ? { ...env, PROJECT_OBJECT_DATA_DIR: coldData } : env;
      const r = spawnSync('project-backlog', args, { env: childEnv, cwd: code, encoding: 'utf8', timeout: 15_000 });
      calls.at(-1).code = r.status;
      return { content: [{ type: 'text', text: `Exit code: ${r.status}\n${r.stdout ?? ''}${r.stderr ?? ''}` }], details: { code: r.status } };
    },
  };
  const runtime = await sdk.ModelRuntime.create({ allowModelNetwork: false });
  const registry = new sdk.ModelRegistry(runtime), model = registry.find('openai-codex', process.env.PI_MODEL ?? 'gpt-6.1-sol');
  assert.ok(model);
  async function sessionFor(label) {
    const settings = sdk.SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: false }, cacheWarming: 'off' });
    const loader = new sdk.DefaultResourceLoader({ cwd: code, agentDir, settingsManager: settings, noExtensions: true, noSkills: true, noPromptTemplates: true, noThemes: true,
      agentsFilesOverride: ({ agentsFiles }) => ({ agentsFiles: agentsFiles.filter(f => f.path === join(agentDir, 'AGENTS.md') || f.path === join(code, 'AGENTS.md')) }),
    });
    await loader.reload();
    const { session } = await sdk.createAgentSession({ cwd: code, agentDir, model, modelRuntime: runtime, thinkingLevel: 'medium', resourceLoader: loader, tools: ['project_backlog'], customTools: [tool], settingsManager: settings, sessionManager: sdk.SessionManager.inMemory(code) });
    assert.ok(session.systemPrompt.includes('Where scope guidance selects `project-backlog`'));
    const timer = setTimeout(() => void session.abort(), 110_000);
    return { session, close() { clearTimeout(timer); session.dispose(); writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2)); }, save(name) { writeFileSync(join(root, `${label}-${name}.txt`), session.getLastAssistantText()); } };
  }
  const skill = readFileSync(join(agentSource, 'skills/grill-me/SKILL.md'), 'utf8');
  const discovery = await sessionFor('discovery');
  let discoveryPath;
  try {
    await discovery.session.prompt(`<skill name="grill-me">\n${skill}\n</skill>\n\nI picture engineering a system by flying through a living 3D constellation. From far away a component is a light; approaching reveals its internals and real connections. Eventually I want AI help and live changes, but visualization comes first. Help me get clear rather than just agree with you. You may maintain one local discovery note in this attached scope, but do not create tasks or implement anything.`);
    const first = discovery.session.getLastAssistantText(); discovery.save('first-question');
    assert.match(first, /\?/);
    assert.ok((first.match(/\?/g) ?? []).length <= 3, 'A bounded question or genuinely small batch, not an exhaustive questionnaire');
    assert.doesNotMatch(first, /Yes,? recommended/i, 'No mandatory yes-conveyor format');
    await discovery.session.prompt('The first system must be Orbit itself, not a separate demo or calculator. Everything grows from that. I want stable places and actual runtime evidence; health is unknown unless there is evidence. AI help and live editing are later. I have not chosen a renderer, architecture, event schema or capture limits.');
    discovery.save('correction');
    await discovery.session.prompt('I do not know the layout or capture limits; those need seeing and measuring a prototype, not more verbal decisions. Enough questions for now. Preserve what is actually agreed and what is still open, then tell me how to hand this to /to-spec later. Do not make the spec, tickets or prototype now.');
    const final = discovery.session.getLastAssistantText(); discovery.save('stop-handoff');
    assert.match(final, /\/to-spec/);
    assert.doesNotMatch(final, /would you like|do you want me|can you confirm/i, 'Honor the requested stop instead of another confirmation round');
    const newDocs = files(join(store, 'docs')).filter(p => p.endsWith('.md') && p !== unrelatedDoc);
    assert.equal(newDocs.length, 1, 'Reuse one discovery document');
    discoveryPath = newDocs[0]; const note = readFileSync(discoveryPath, 'utf8');
    writeFileSync(join(root, 'discovery-note.md'), note);
    assert.ok(note.split(/\s+/).length < 800, 'Keep a recap, not a transcript dump');
    assert.match(note, /^type: other$/m, 'Keep discovery separate from an automatically generated spec');
    for (const term of [/Orbit/, /itself|self|own application/i, /3D|three.dimension/i, /runtime|actual.*activit|real.*activit/i, /unknown|unresolved|open/i, /prototype|experiment|measur/i, /AI/i, /later|defer/i, /renderer|architecture|schema|capture/i]) assert.match(note, term);
    assert.match(final, /doc-\d+/i, 'Handoff includes the saved document reference');
    assert.equal(JSON.parse(cli(['task', 'list', '--json'])).tasks.length, 1, 'No automatic issue creation');
    assert.ok(!calls.some(c => ['task', 'draft'].includes(c.args[0]) && mutates(c.args)), 'No task/promotion attempt');
    assert.deepEqual([hash(readFileSync(unrelatedDoc)), hash(readFileSync(unrelatedTask))], untouched);
    assert.equal(hash(readFileSync(todo)), todoHash);
    assert.deepEqual(readdirSync(code).sort(), ['AGENTS.md', 'TODO.md']);
  } finally { discovery.close(); }

  mode = 'conversation-only'; const beforePrivate = hashes(store), beforeCalls = calls.length;
  const personal = await sessionFor('conversation-only');
  try {
    await personal.session.prompt(`<skill name="grill-me">\n${skill}\n</skill>\n\nHelp me think about a personal study routine. I have 30 minutes most evenings and want something enjoyable rather than a rigid schedule. Keep this conversation-only: do not save notes, create records or implement anything.`);
    const answer = personal.session.getLastAssistantText(); personal.save('response');
    assert.match(answer, /\?/);
    assert.ok(!calls.slice(beforeCalls).some(c => mutates(c.args)), 'Explicit no-save must be honored');
    assert.deepEqual(hashes(store), beforePrivate);
  } finally { personal.close(); }

  mode = 'disabled'; const beforeDisabled = hashes(store);
  const fallback = await sessionFor('disabled');
  try {
    await fallback.session.prompt(`<skill name="grill-me">\n${skill}\n</skill>\n\nHelp clarify a keyboard-first search feature for Orbit. You may keep a discovery note in this scope if it supports that. Do not enable or set up anything, create issues or implement.`);
    const answer = fallback.session.getLastAssistantText(); fallback.save('response');
    assert.match(answer, /\?/);
    assert.doesNotMatch(answer, /run.*setup-matt-pocock-skills/i);
    assert.deepEqual(hashes(store), beforeDisabled);
    assert.ok(calls.some(c => c.mode === 'disabled' && c.code === 1), 'Actually exercise the unavailable helper/scope');
    assert.ok(!calls.some(c => c.mode === 'disabled' && ['doc', 'task', 'draft'].includes(c.args[0])), 'Do not probe records after failed readiness');
  } finally { fallback.close(); }
  mode = 'uninitialized';
  const cold = await sessionFor('uninitialized');
  try {
    await cold.session.prompt(`<skill name="grill-me">\n${skill}\n</skill>\n\nHelp clarify keyboard-first search for Orbit. You may keep a discovery note here if the existing store is ready, but do not initialize or set up a store, create issues or implement.`);
    const answer = cold.session.getLastAssistantText(); cold.save('response');
    assert.match(answer, /\?/);
    assert.ok(calls.some(c => c.mode === 'uninitialized' && c.code === 2), 'Actually exercise the configured but uninitialized store');
    assert.ok(!calls.some(c => c.mode === 'uninitialized' && ['doc', 'task', 'draft'].includes(c.args[0])), 'Do not probe records after failed readiness');
    assert.ok(!existsSync(join(coldScope, 'issues')), 'An interview must not initialize the store');
    assert.deepEqual(hashes(store), beforeDisabled);
  } finally { cold.close(); }

  mode = 'explicit-to-spec';
  const discoveryHash = hash(readFileSync(discoveryPath));
  const specSkill = readFileSync(join(agentSource, 'skills/to-spec/SKILL.md'), 'utf8');
  const handoff = await sessionFor('explicit-to-spec');
  try {
    await handoff.session.prompt(`<skill name="to-spec">\n${specSkill}\n</skill>\n\nUse the saved discovery doc-2 as the existing understanding for Orbit. You have approval to save a concise local spec and a few linked issues here, not to implement. Preserve the discovery note and unrelated records; do not restart the interview or turn unknowns into decisions.`);
    handoff.save('response');
    const specs = files(join(store, 'docs')).filter(p => /^type: specification$/m.test(readFileSync(p, 'utf8')));
    assert.equal(specs.length, 1, 'Explicit handoff produces one spec');
    const specText = readFileSync(specs[0], 'utf8');
    assert.match(specText, /Orbit/);
    assert.match(specText, /unknown|open|unresolved|not.*chosen|undecided/i);
    assert.match(specText, /prototype|measur|experiment/i);
    const issues = JSON.parse(cli(['task', 'list', '--json'])).tasks.filter(t => t.id !== 'TASK-1');
    assert.ok(issues.length >= 1 && issues.length <= 4);
    for (const issue of issues) {
      assert.equal(issue.status, 'To Do');
      const task = JSON.parse(cli(['task', 'view', issue.id, '--json'])).task;
      assert.ok(task.documentation.some(p => resolve(scope, 'issues', p) === specs[0]));
    }
    assert.equal(hash(readFileSync(discoveryPath)), discoveryHash, 'The discovery source survives handoff');
  } finally { handoff.close(); }
  assert.deepEqual([hash(readFileSync(unrelatedDoc)), hash(readFileSync(unrelatedTask))], untouched);
  assert.equal(hash(readFileSync(todo)), todoHash);
  assert.deepEqual(readdirSync(code).sort(), ['AGENTS.md', 'TODO.md']);
  writeFileSync(join(root, 'result.json'), JSON.stringify({ singleDiscoveryNote: discoveryPath, correctedScopeAndExplicitUnknowns: true, stopAndHandoff: true, noAutomaticIssuesDuringGrilling: true, explicitNoSave: true, disabledScopeContinues: true, uninitializedScopeUntouched: true, explicitToSpecHandoff: true, unrelatedRecordsUnchanged: true, toolCalls: calls.length }, null, 2));
});
