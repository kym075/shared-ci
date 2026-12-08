import assert from 'node:assert/strict';
import { execFileSync, spawnSync } from 'node:child_process';
import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const checker = fileURLToPath(new URL('../checks/diff-check.mjs', import.meta.url));

function check(t, change, head = 'HEAD') {
  const repo = mkdtempSync(join(tmpdir(), 'shared-ci-diff-'));
  t.after(() => rmSync(repo, { recursive: true, force: true }));
  const git = (...args) => execFileSync('git', args, { cwd: repo, encoding: 'utf8' }).trim();
  git('init', '-q', '-b', 'main');
  git('config', 'user.name', 'Test');
  git('config', 'user.email', 'test@example.invalid');
  writeFileSync(join(repo, 'notes.txt'), 'legacy whitespace \n');
  git('add', '.');
  git('commit', '-qm', 'base');
  const base = git('rev-parse', 'HEAD');
  git('checkout', '-qb', 'topic');
  writeFileSync(join(repo, 'notes.txt'), `legacy whitespace \n${change}`);
  git('commit', '-qam', 'topic');
  return spawnSync(process.execPath, [checker, repo, base, head], { encoding: 'utf8' });
}

test('accepts a clean addition without requiring legacy lines to be fixed', (t) => {
  const result = check(t, 'clean\n');
  assert.equal(result.status, 0, result.stderr);
});

test('rejects trailing whitespace on a new line', (t) => {
  const result = check(t, 'new whitespace \n');
  assert.notEqual(result.status, 0);
  assert.match(result.stdout, /trailing whitespace/);
});

test('rejects new conflict markers', (t) => {
  const result = check(t, '<<<<<<< HEAD\na\n=======\nb\n>>>>>>> other\n');
  assert.notEqual(result.status, 0);
  assert.match(result.stdout, /conflict marker/);
});

test('rejects a missing head commit rather than reporting success', (t) => {
  const result = check(t, 'clean\n', 'missing');
  assert.notEqual(result.status, 0);
  assert.match(result.stderr, /Cannot resolve commit/);
});
