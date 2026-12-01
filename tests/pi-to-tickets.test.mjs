// PI_TICKETS_CORE=/path/to/pi-monorepo/dist/core node --test tests/pi-to-tickets.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import test from 'node:test';

if (!process.env.PI_TICKETS_CORE) throw new Error('Set PI_TICKETS_CORE to the installed Pi dist/core directory');
const core = resolve(process.env.PI_TICKETS_CORE);
const { loadPromptTemplates, expandPromptTemplate } = await import(pathToFileURL(join(core, 'prompt-templates.js')));
const { loadSkillsFromDir } = await import(pathToFileURL(join(core, 'skills.js')));
const agentDir = process.env.PI_TICKETS_AGENT_DIR ?? fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const { templates, diagnostics } = loadPromptTemplates({ cwd: agentDir, agentDir, promptPaths: [], includeDefaults: true });

for (const name of ['grill-me', 'to-spec', 'to-tickets']) {
  test(`${name} loads once and is explicit-only with retained license`, () => {
    const result = loadSkillsFromDir({ dir: join(agentDir, 'skills', name), source: 'user' });
    assert.deepEqual(result.diagnostics, []);
    assert.equal(result.skills.length, 1);
    assert.equal(result.skills[0].name, name);
    assert.equal(result.skills[0].disableModelInvocation, true);
    assert.match(readFileSync(join(agentDir, 'skills', name, 'LICENSE'), 'utf8'), /Copyright \(c\) 2026 Matt Pocock/);
  });
}

test('/to-tickets expands via the real Pi template loader without interpolating literal arguments twice', () => {
  assert.deepEqual(diagnostics, []);
  assert.equal(templates.filter(t => t.name === 'to-tickets').length, 1);
  for (const [input, focus] of [
    ['/to-tickets', ''], ['/to-tickets doc-2', 'doc-2'],
    ['/to-tickets "a spec with spaces"', 'a spec with spaces'],
    ['/to-tickets literal $1 and $ARGUMENTS', 'literal $1 and $ARGUMENTS'],
  ]) {
    const expanded = expandPromptTemplate(input, templates);
    assert.notEqual(expanded, input);
    assert.match(expanded, /Read the to-tickets skill at ~\/.config\/pi\/agent\/skills\/to-tickets\/SKILL.md/);
    assert.equal(expanded.trimEnd().split('\n').at(-1), focus || 'Optional spec reference or focus:');
  }
});

test('planning skills gate record access on the non-initializing enabled probe', () => {
  for (const name of ['to-spec', 'to-tickets']) {
    const text = readFileSync(join(agentDir, 'skills', name, 'SKILL.md'), 'utf8');
    assert.ok(text.indexOf('project-backlog enabled') < text.indexOf('task list --plain'));
    assert.match(text, /exit 2|Exit 2/);
    assert.match(text, /foreign bare ID/);
  }
});
