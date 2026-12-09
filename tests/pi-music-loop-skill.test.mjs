// PI_MUSIC_CORE=/installed/pi/dist/core node --test tests/pi-music-loop-skill.test.mjs
// PI_MUSIC_AGENT_DIR optionally verifies deployed skill instead of canonical source.
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { resolve, join } from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import test from 'node:test';
if (!process.env.PI_MUSIC_CORE) throw new Error('Set PI_MUSIC_CORE');
const { loadSkillsFromDir } = await import(pathToFileURL(join(resolve(process.env.PI_MUSIC_CORE), 'skills.js')));
const agent = process.env.PI_MUSIC_AGENT_DIR ?? fileURLToPath(new URL('../home/config/pi/', import.meta.url));
const dir = join(agent, 'skills/music-loop-extraction');
const result = loadSkillsFromDir({ dir, source: 'user' });
test('music-loop-extraction is discovered without warnings and can be automatically selected', () => {
  assert.deepEqual(result.diagnostics, []);
  assert.equal(result.skills.length, 1);
  assert.equal(result.skills[0].name, 'music-loop-extraction');
  assert.equal(result.skills[0].disableModelInvocation, false);
});
test('workflow and helper links exist; tools are pinned after deployment', () => {
  for (const path of ['SKILL.md', 'references/workflow.md', 'scripts/loop_pcm.py'])
    assert.ok(existsSync(join(dir, path)), path);
  const skill = readFileSync(join(dir, 'SKILL.md'), 'utf8');
  for (const text of ['Arrangement', 'Phrase entry', 'Intro → loop', 'actual first sound', 'preserve', 'permission'])
    assert.ok(skill.toLowerCase().includes(text.toLowerCase()), text);
  if (process.env.PI_MUSIC_AGENT_DIR) {
    const tools = readFileSync(join(dir, 'references/tools.md'), 'utf8');
    assert.doesNotMatch(tools, /@(python|ffmpeg|aubio)@/);
    const paths = [...tools.matchAll(/'(\/nix\/store\/[^']+\/bin\/[^']+)'/g)].map(m => m[1]);
    assert.equal(paths.length, 6);
    for (const path of paths) assert.ok(existsSync(path), path);
  } else {
    assert.ok(existsSync(join(dir, 'references/tools.md.in')));
  }
});
