"""One scan of the shared CI reporting pilot; no external writes with --dry-run."""
import argparse
import base64
import fcntl
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

TARGET = 'kym075/Tsukushi-notebook'
CENTRAL = 'kym075/shared-ci'
WORKFLOW = 'tsukushi-diff-pilot.yml'
WORKFLOW_ID = 450633281
TRUSTED_REV = os.environ.get('SHARED_CI_REV', '')
APP_ID = 6110925
CHECK = 'shared-ci / diff'
GH = os.environ.get('SHARED_CI_GH', 'gh')
KEY = Path(os.environ.get('SHARED_CI_KEY', '~/.config/shared-ci/github-app.pem')).expanduser()


def gh(*args, timeout=35):
    result = subprocess.run([GH, *args], capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f'GitHub CLI {args[0]} failed (exit {result.returncode})')
    return result.stdout


def snapshot(pr):
    if pr['state'] != 'open' or pr['base']['ref'] != 'main':
        return None
    number = pr['number']
    if type(number) is not int or not 0 < number <= 9_999_999_999:
        raise ValueError('Invalid PR number')
    if pr['base']['repo']['full_name'] != TARGET:
        raise ValueError('Unexpected PR target')
    pair = (number, pr['base']['sha'], pr['head']['sha'])
    if not all(re.fullmatch(r'[a-f0-9]{40}', sha) for sha in pair[1:]):
        raise ValueError('Invalid commit SHA')
    return pair


def check_id(number, base, head):
    return f'tsukushi-diff:{TRUSTED_REV}:{number}:{base}:{head}'


def completed(client, number, base, head):
    return any(c['app']['id'] == APP_ID and c['name'] == CHECK and c['head_sha'] == head
               and c['status'] == 'completed' and c['conclusion'] in ('success', 'failure')
               and c['external_id'] == check_id(number, base, head) for c in client.checks(head))


def scan(client, dry=False):
    for item in client.open_prs():
        current = snapshot(item)
        if current is None or completed(client, *current):
            continue
        number, base, head = current
        if snapshot(client.pr(number)) != current:
            continue
        if dry:
            return f'PR #{number} unchecked'
        run = client.dispatch(*current)
        outcome = client.result(run, *current)
        if snapshot(client.pr(number)) != current:
            return f'PR #{number} changed'
        client.publish(*current, run, outcome)
        return f'PR #{number} {outcome}'
    return ''


def log_matches(log, number, base, head):
    lines = [re.sub(r'^\d{4}-\d{2}-\d{2}T\S+\s+', '', line.rsplit('\t', 1)[-1].strip()) for line in log.splitlines()]
    for key, value in {'PR_NUMBER': number, 'BASE_SHA': base, 'HEAD_SHA': head}.items():
        values = [line.split(': ', 1)[1] for line in lines if line.startswith(key + ': ')]
        if values != [str(value)]:
            return False
    return True


def api(path, token, body=None, method=None):
    request = urllib.request.Request('https://api.github.com' + path,
        None if body is None else json.dumps(body).encode(), method=method, headers={
        'Authorization': 'Bearer ' + token, 'Accept': 'application/vnd.github+json',
        'Content-Type': 'application/json', 'X-GitHub-Api-Version': '2026-03-10'})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            data = response.read()
            return json.loads(data) if data else None
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'{request.get_method()} {path}: HTTP {exc.code}') from None


def sign():
    if KEY.is_symlink() or not KEY.is_file() or KEY.stat().st_mode & 0o777 != 0o600 or KEY.stat().st_uid != os.getuid():
        raise PermissionError('Expected an owner-only App key')
    def b64(b):
        return base64.urlsafe_b64encode(b).rstrip(b'=')
    now = int(time.time())
    prefix = b64(b'{"alg":"RS256","typ":"JWT"}') + b'.' + b64(json.dumps(
        {'iat': now - 60, 'exp': now + 480, 'iss': str(APP_ID)}).encode())
    sig = subprocess.run(['openssl', 'dgst', '-sha256', '-sign', str(KEY)], input=prefix,
                         capture_output=True, check=True, timeout=10).stdout
    return (prefix + b'.' + b64(sig)).decode()


class GitHub:
    def open_prs(self):
        return [item for page in json.loads(gh('api', '--paginate', '--slurp',
                f'repos/{TARGET}/pulls?state=open&base=main&sort=created&direction=asc&per_page=100'))
                for item in page]

    def pr(self, number):
        return json.loads(gh('api', f'repos/{TARGET}/pulls/{number}'))

    def checks(self, head):
        return json.loads(gh('api', f'repos/{TARGET}/commits/{head}/check-runs?app_id={APP_ID}&check_name=shared-ci%20%2F%20diff&per_page=100'))['check_runs']

    def dispatch(self, number, base, head):
        repo = json.loads(gh('api', f'repos/{CENTRAL}'))
        rev = gh('api', f'repos/{CENTRAL}/branches/main', '--jq', '.commit.sha').strip()
        if repo['visibility'] != 'public' or not re.fullmatch(r'[a-f0-9]{40}', TRUSTED_REV) or rev != TRUSTED_REV:
            raise RuntimeError('Expected public shared-ci at the approved workflow revision')
        out = gh('workflow', 'run', WORKFLOW, '-R', CENTRAL, '--ref', 'main',
                 '-f', f'pr_number={number}', '-f', f'base_sha={base}', '-f', f'head_sha={head}')
        match = re.fullmatch(rf'https://github\.com/{CENTRAL}/actions/runs/([1-9][0-9]*)', out.strip())
        if not match:
            raise RuntimeError('Dispatch did not return an unambiguous run ID')
        print(f'Dispatched run {match[1]} for {head[:7]}', flush=True)
        return int(match[1])

    def result(self, run, number, base, head):
        endpoint = f'repos/{CENTRAL}/actions/runs/{run}'
        for _ in range(20):
            try:
                info = json.loads(gh('api', endpoint))
            except RuntimeError:
                time.sleep(5)
                continue
            if (info['id'], info['workflow_id'], info['event'], info['head_sha']) != (run, WORKFLOW_ID, 'workflow_dispatch', TRUSTED_REV):
                raise RuntimeError('Unexpected run identity or workflow revision')
            if info['status'] == 'completed':
                break
            time.sleep(5)
        else:
            raise TimeoutError('Run did not complete within the poll limit')
        log = gh('run', 'view', str(run), '-R', CENTRAL, '--log')
        if not log_matches(log, number, base, head):
            raise RuntimeError('Run log did not confirm the exact target')
        conclusion = info['conclusion']
        if conclusion not in ('success', 'failure'):
            raise RuntimeError('Run did not return pass or fail')
        if conclusion == 'failure' and not re.search(r':\d+: (trailing whitespace|leftover conflict marker|new blank line at EOF|space before tab)', log):
            raise RuntimeError('Infrastructure or setup failure; no check published')
        return conclusion

    def publish(self, number, base, head, run, outcome):
        jwt = sign()
        repo = f'/repos/{TARGET}'
        installation = api(repo + '/installation', jwt)
        if (installation['app_id'], installation['repository_selection'], installation['permissions'].get('checks')) != (APP_ID, 'selected', 'write'):
            raise RuntimeError('Unexpected App installation or permissions')
        installation_id = installation['id']
        token = api(f'/app/installations/{installation_id}/access_tokens', jwt,
                    {'repositories': ['Tsukushi-notebook'], 'permissions': {'checks': 'write'}})['token']
        try:
            if [r['full_name'] for r in api('/installation/repositories', token)['repositories']] != [TARGET]:
                raise RuntimeError('Unexpected token scope')
            if any(c['app']['id'] == APP_ID and c['name'] == CHECK and c['external_id'] == check_id(number, base, head) and c['conclusion'] in ('success', 'failure') for c in self.checks(head)):
                return
            url = f'https://github.com/{CENTRAL}/actions/runs/{run}'
            endpoint = repo + '/check-runs'
            record = api(endpoint, token, {'name': CHECK, 'head_sha': head, 'details_url': url,
                         'external_id': check_id(number, base, head), 'status': 'completed', 'conclusion': outcome,
                         'output': {'title': 'Shared CI diff pilot', 'summary': 'See the shared-ci run for details.'}})
            record = api(f"{endpoint}/{record['id']}", token)
            if (record['app']['id'], record['head_sha'], record['conclusion'], record['details_url']) != (APP_ID, head, outcome, url):
                raise RuntimeError('Check Run read-back mismatch')
            print(f"Verified check {record['id']} for {head[:7]}", flush=True)
        finally:
            api('/installation/token', token, method='DELETE')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    if args.dry_run:
        result = scan(GitHub(), dry=True)
        print(result or 'No unchecked open PR targeting main')
        return
    os.umask(0o077)
    with KEY.with_name('tsukushi-rollout.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print('Another pilot scan is active')
            return
        result = scan(GitHub())
        if result:
            print(result)


if __name__ == '__main__':
    main()
