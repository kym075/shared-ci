import { spawnSync } from 'node:child_process';

const [cwd, base, head, ...extra] = process.argv.slice(2);
if (!cwd || !base || !head || extra.length) {
  console.error('Usage: node checks/diff-check.mjs <repo-dir> <base-ref> <head-ref>');
  process.exit(2);
}

function git(args, options = {}) {
  const result = spawnSync('git', args, { cwd, encoding: 'utf8', ...options });
  if (result.error) throw result.error;
  if (result.status === null) throw new Error('Git did not finish');
  return result;
}

function commit(ref) {
  const result = git(['rev-parse', '--verify', '--end-of-options', `${ref}^{commit}`]);
  if (result.status !== 0) throw new Error(`Cannot resolve commit: ${ref}`);
  return result.stdout.trim();
}

try {
  const result = git(
    [
      '-c',
      'core.whitespace=blank-at-eol,blank-at-eof,space-before-tab,cr-at-eol',
      'diff',
      '--check',
      '--no-ext-diff',
      '--no-textconv',
      `${commit(base)}...${commit(head)}`,
      '--',
    ],
    { stdio: 'inherit' },
  );
  process.exitCode = result.status;
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}
