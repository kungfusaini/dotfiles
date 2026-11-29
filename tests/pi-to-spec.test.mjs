// PI_SPEC_CORE=/path/to/pi-monorepo/dist/core node --test tests/pi-to-spec.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import test from 'node:test';

if (!process.env.PI_SPEC_CORE) throw new Error('Set PI_SPEC_CORE to the installed Pi dist/core directory');
const core = resolve(process.env.PI_SPEC_CORE);
const { loadPromptTemplates, expandPromptTemplate } = await import(pathToFileURL(join(core, 'prompt-templates.js')));
const { loadSkillsFromDir } = await import(pathToFileURL(join(core, 'skills.js')));
const agentDir = process.env.PI_SPEC_AGENT_DIR ?? fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const { templates, diagnostics } = loadPromptTemplates({ cwd: agentDir, agentDir, promptPaths: [], includeDefaults: true });
const result = loadSkillsFromDir({ dir: join(agentDir, 'skills/to-spec'), source: 'user' });

test('to-spec loads as one explicit-only skill with retained upstream license', () => {
  assert.deepEqual(result.diagnostics, []);
  assert.equal(result.skills.length, 1);
  assert.equal(result.skills[0].name, 'to-spec');
  assert.equal(result.skills[0].disableModelInvocation, true);
  assert.match(readFileSync(join(agentDir, 'skills/to-spec/LICENSE'), 'utf8'), /Matt Pocock/);
});

test('/to-spec is a real prompt command and preserves optional literal arguments', () => {
  assert.deepEqual(diagnostics, []);
  assert.equal(templates.filter(t => t.name === 'to-spec').length, 1);
  for (const [input, focus] of [
    ['/to-spec', ''],
    ['/to-spec next milestone', 'next milestone'],
    ['/to-spec "an idea with spaces"', 'an idea with spaces'],
    ['/to-spec literal $1 and $ARGUMENTS', 'literal $1 and $ARGUMENTS'],
  ]) {
    const expanded = expandPromptTemplate(input, templates);
    assert.notEqual(expanded, input);
    assert.match(expanded, /Read the to-spec skill at ~\/\.config\/pi\/agent\/skills\/to-spec\/SKILL\.md/);
    assert.equal(expanded.trimEnd().split('\n').at(-1), focus || 'Optional focus:');
  }
});
