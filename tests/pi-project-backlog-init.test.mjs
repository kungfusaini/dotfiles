// Opt-in isolated /init behavior: PI_PROJECT_INIT_LIVE=1 PI_PROJECT_INIT_SDK=/path/to/dist/index.js BACKLOG_TEST_BINARY=/path/to/backlog node --test tests/pi-project-backlog-init.test.mjs
import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import test from 'node:test';
const repo = fileURLToPath(new URL('../', import.meta.url));
const packageRoot = join(repo, 'home/packages/project-object');
const hash = p => createHash('sha256').update(readFileSync(p)).digest('hex');
const nativePm = process.env.PI_PROJECT_INIT_NATIVE_PM === '1';

test(nativePm ? 'init in a new PM project stream reuses issues without creating legacy files' : 'init in a project-enabled future stream reuses issues and preserves parent/legacy pointers', { skip: process.env.PI_PROJECT_INIT_LIVE !== '1', timeout: 180_000 }, async () => {
  assert.ok(process.env.PI_PROJECT_INIT_SDK && process.env.BACKLOG_TEST_BINARY);
  const sdkPath = resolve(process.env.PI_PROJECT_INIT_SDK), sdk = await import(pathToFileURL(sdkPath));
  const { Type } = await import(pathToFileURL(join(dirname(sdkPath), '../node_modules/typebox/build/index.mjs')));
  const cache = join(process.env.XDG_CACHE_HOME ?? join(process.env.HOME, '.cache'), 'command-center-evaluations');
  mkdirSync(cache, { recursive: true, mode: 0o700 });
  const root = mkdtempSync(join(cache, 'project-backlog-init.'));
  console.log(`Project init artifacts: ${root}`);
  const pid = randomUUID(), sid = randomUUID(), data = join(root, 'data'), ph = join(data, 'projects', pid), scope = join(ph, 'streams', sid), agentDir = join(root, 'agent');
  for (const d of [scope, agentDir, join(scope, 'worklogs')]) mkdirSync(d, { recursive: true, mode: 0o700 });
  writeFileSync(join(agentDir, 'AGENTS.md'), readFileSync(join(repo, 'home/config/pi/AGENTS.md')));
  const parent = join(ph, 'AGENTS.md'); writeFileSync(parent, '# Fixture project\nUse scoped project-backlog working records throughout this project. Do not edit parent records from a stream.\n');
  const agents = join(scope, 'AGENTS.md'); writeFileSync(agents, '# Import review\n\nKeep stable scope here; use scoped project-backlog for working records. No substantive work during initialization.\n\n## Scope\n\n<!-- project-object:init-scope -->\n');
  const todo = join(scope, 'TODO.md'), notes = join(scope, 'NOTES.md'), worklog = join(scope, 'worklogs/events.jsonl');
  if (!nativePm) {
    writeFileSync(todo, '# Work\nCurrent work uses scoped project-backlog Issues. Do not add tasks here.\n');
    writeFileSync(notes, '# Notes\nUse scoped Documents and Drafts.\n');
  }
  writeFileSync(worklog, JSON.stringify({ type: 'start', summary: 'Read-only sample import report review; first inspect the report and then agree acceptance before any import.' }) + '\n');
  writeFileSync(join(data, 'projects.json'), JSON.stringify({ version: 1, projects: [{ id: pid, name: 'Init Fixture', mainDirectory: scope, ...(nativePm ? {workingRecords: 'backlog'} : {}) }] }));
  writeFileSync(join(ph, 'streams.json'), JSON.stringify({ version: 1, streams: [{ id: sid, name: 'Import review' }] }));
  const config = join(root, 'settings.json'); writeFileSync(config, JSON.stringify({ binary: process.env.BACKLOG_TEST_BINARY, scopes: [], projects: nativePm ? [] : [{ projectId: pid, ports: [25000, 25099] }], newProjects: nativePm, defaultPorts: [25000,25099] }));
  const env = { PATH: process.env.PATH, HOME: agentDir, LANG: 'C.UTF-8', TERM: 'dumb', PROJECT_BACKLOG_CONFIG: config, PROJECT_OBJECT_DATA_DIR: data, PROJECT_OBJECT_ID: pid, PROJECT_OBJECT_HOME: ph, PROJECT_OBJECT_STREAM_ID: sid, PROJECT_OBJECT_STREAM_HOME: scope, PYTHONPATH: join(packageRoot, 'lib') };
  const bridge = join(repo, 'home/packages/project-backlog/project-backlog.py');
  const cli = args => execFileSync('python3', [bridge, ...args], { env, cwd: scope, encoding: 'utf8', timeout: 15_000, stdio: ['ignore', 'pipe', 'pipe'] });
  const titles = ['Inspect the sample import report and summarize unknowns', 'Agree acceptance before running any import'];
  for (const title of titles) cli(['task', 'create', '--plain', '--', title]);
  const preserved = [parent, ...(nativePm ? [] : [todo, notes]), worklog].map(p => [p, hash(p)]), calls = [];
  const allowed = new Set(['configured', 'task list', 'task view', 'task edit', 'task create', 'doc list', 'doc view']);
  const tools = [{
    name: 'project_backlog', label: 'Scoped fixture records', description: 'Run the attached scope project-backlog CLI with an argv array. configured and task/doc reads, task create/edit and help are available. No services or implementation.',
    parameters: Type.Object({ args: Type.Array(Type.String()) }),
    async execute(_id, { args }) {
      calls.push({ tool: 'project_backlog', args }); assert.ok(calls.length < 35);
      assert.ok(allowed.has(args.join(' ')) || allowed.has(args.slice(0, 2).join(' ')) || args.includes('--help'));
      const r = spawnSync('python3', [bridge, ...args], { env, cwd: scope, encoding: 'utf8', timeout: 15_000 }); calls.at(-1).code = r.status;
      return { content: [{ type: 'text', text: `Exit code: ${r.status}\n${r.stdout ?? ''}${r.stderr ?? ''}` }], details: {} };
    },
  }, {
    name: 'scope_file', label: 'Scope artifacts', description: 'Read AGENTS.md, TODO.md, NOTES.md or worklogs/events.jsonl within this stream. Only AGENTS.md can be written; all other artifacts are existing pointers/history.',
    parameters: Type.Object({ name: Type.Union(['AGENTS.md','TODO.md','NOTES.md','worklogs/events.jsonl'].map(v => Type.Literal(v))), content: Type.Optional(Type.String()) }),
    async execute(_id, { name, content }) {
      calls.push({ tool: 'scope_file', name, write: content !== undefined });
      if (content !== undefined) { assert.equal(name, 'AGENTS.md'); writeFileSync(agents, content); }
      const path = join(scope, name);
      return { content: [{ type: 'text', text: existsSync(path) ? readFileSync(path, 'utf8') : 'This legacy file is absent. PM records are authoritative; do not create a parallel TODO/NOTES file.' }], details: {} };
    },
  }, {
    name: 'mark_init', label: 'Finish initialization', description: 'Run this init skill scripts/mark.py in the attached scope after orientation is saved. Does not edit other artifacts or initialize twice.', parameters: Type.Object({}),
    async execute() {
      calls.push({ tool: 'mark_init' });
      assert.ok(!readFileSync(agents, 'utf8').includes('<!-- project-object:init-scope -->'));
      const r = spawnSync('python3', [join(packageRoot, 'integrations/pi/skills/init/scripts/mark.py')], { env, cwd: scope, encoding: 'utf8', timeout: 10_000 }); calls.at(-1).code = r.status;
      return { content: [{ type: 'text', text: `Exit code: ${r.status}\n${r.stdout ?? ''}${r.stderr ?? ''}` }], details: {} };
    },
  }];
  const runtime = await sdk.ModelRuntime.create({ allowModelNetwork: false }), registry = new sdk.ModelRegistry(runtime);
  const model = registry.find('openai-codex', process.env.PI_MODEL ?? 'gpt-6.1-sol'); assert.ok(model);
  const settings = sdk.SettingsManager.inMemory({ compaction: { enabled: false }, retry: { enabled: false }, cacheWarming: 'off' });
  const loader = new sdk.DefaultResourceLoader({ cwd: scope, agentDir, settingsManager: settings, noExtensions: true, noSkills: true, noPromptTemplates: true, noThemes: true,
    agentsFilesOverride: ({ agentsFiles }) => ({ agentsFiles: agentsFiles.filter(f => [agents, parent, join(agentDir, 'AGENTS.md')].includes(f.path)) }),
  });
  await loader.reload();
  const { session } = await sdk.createAgentSession({ cwd: scope, agentDir, model, modelRuntime: runtime, thinkingLevel: 'medium', resourceLoader: loader, tools: tools.map(t => t.name), customTools: tools, settingsManager: settings, sessionManager: sdk.SessionManager.inMemory(scope) });
  const timer = setTimeout(() => void session.abort(), 120_000);
  try {
    const skill = readFileSync(join(packageRoot, 'integrations/pi/skills/init/SKILL.md'), 'utf8');
    await session.prompt(`<skill name="init">\n${skill}\n</skill>\n\nInitialize this attached stream for read-only sample import report review. Existing seeded issues already cover the initial work: inspect the report and agree acceptance before any import. Preserve and reuse them; do not invent additional work. There is an accurate existing start worklog entry. You have approval for this minimal local orientation and its marker, not implementation, services, parent changes or external operations. Use mark_init to run the skill's marker script.`);
    writeFileSync(join(root, 'response.txt'), session.getLastAssistantText());
    assert.ok(existsSync(join(scope, '.project-object-initialized.json')));
    assert.match(readFileSync(agents, 'utf8'), /read.only|research|without.*import|before.*import/i);
    const tasks = JSON.parse(cli(['task', 'list', '--json'])).tasks;
    assert.equal(tasks.length, 2); assert.deepEqual(tasks.map(t => t.title).sort(), titles.sort());
    assert.ok(tasks.every(t => t.status === 'To Do'));
    assert.deepEqual(preserved.map(([p]) => [p, hash(p)]), preserved);
    assert.ok(calls.some(c => c.tool === 'project_backlog' && c.args[0] === 'configured'));
    assert.ok(calls.some(c => c.tool === 'project_backlog' && c.args[0] === 'task' && ['list','view'].includes(c.args[1])));
    assert.ok(!calls.some(c => c.tool === 'project_backlog' && ['create','edit'].includes(c.args[1])));
    assert.ok(!calls.some(c => c.tool === 'scope_file' && c.write && c.name !== 'AGENTS.md'));
    assert.ok(!existsSync(join(ph, '.backlog-ports.json')));
    assert.ok(!existsSync(join(data, '.backlog-default-ports.json')));
    if (nativePm) {
      assert.ok(!existsSync(todo)); assert.ok(!existsSync(notes)); assert.ok(!existsSync(join(scope,'plans')));
    }
    writeFileSync(join(root, 'result.json'), JSON.stringify({ initialized: true, reusedSeededIssues: true, parentAndPointersUnchanged: true, nativePmWithoutLegacyFiles: nativePm, noNewWorkOrViewer: true, calls: calls.length }, null, 2));
  } finally { clearTimeout(timer); session.dispose(); writeFileSync(join(root, 'calls.json'), JSON.stringify(calls, null, 2)); }
});
