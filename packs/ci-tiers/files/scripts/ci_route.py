"""Decide which CI jobs have work and which tests a change can affect.

Fails closed: any uncertain input (non-PR event, `full_label`, empty diff,
unreadable event or config, parse failure) requires the full suite and every job.
Outputs (GITHUB_OUTPUT): one `<job>=true|false` per job in inert_globs, `tests`
('full' or a space-separated file list), `shard_total`, `matrix`, `reason`.
"""
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess

from ci_affected import affected, load_config

JOBS = ('lint', 'test')


def job_names(config):
    return sorted({*JOBS, *config['inert_globs']})


def root_markdown(path):
    return '/' not in path and path.endswith('.md')


def only(changed, patterns):
    return bool(changed) and all(root_markdown(p) or any(fnmatch.fnmatchcase(p, g) for g in patterns) for p in changed)


def scopes(event_name, event, changed, config, root='.'):
    """Return (reason, jobs, selection); a selection of None means the full suite."""
    everything = {job: True for job in job_names(config)}
    if event_name != 'pull_request':
        return 'non-PR event: full verification', everything, None
    if any(label['name'] == config['full_label'] for label in event['pull_request']['labels']):
        return f'{config["full_label"]} label', everything, None
    if not changed:
        return 'unavailable diff: full verification required', everything, None
    jobs = {job: not only(changed, config['inert_globs'].get(job, [])) for job in job_names(config)}
    if not jobs['test']:
        return 'no test input changed', jobs, []
    tests = affected(changed, root, config)
    if tests is None:
        return 'full suite: change can affect every test', jobs, None
    return f'{len(tests)} affected and smoke test files', jobs, tests


def changed_paths(event):
    pr = event['pull_request']
    base, head = pr['base']['sha'], pr['head']['sha']
    if not all(re.fullmatch('[0-9a-f]{40}', ref) for ref in (base, head)):
        raise ValueError('invalid comparison commits')
    result = subprocess.run(['git', 'diff', '--name-only', '--no-renames', '-z', base + '...' + head],
                            check=True, capture_output=True, timeout=30)
    return [p for p in result.stdout.decode().split('\0') if p]


def shard_plan(tests, total):
    """Never start more shards than there are files; 'full' uses every shard."""
    count = total if tests is None else max(1, min(total, len(tests)))
    return count, {'shard': list(range(1, count + 1))}


def decide(environ, diff=changed_paths, root='.'):
    total = max(1, int(environ.get('SHARD_TOTAL', '1') or '1'))
    try:
        config = load_config(root)
        name = environ['GITHUB_EVENT_NAME']
        event = json.loads(Path(environ['GITHUB_EVENT_PATH']).read_text())
        reason, jobs, tests = scopes(name, event, diff(event) if name == 'pull_request' else [], config, root)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        jobs = {job: True for job in JOBS}
        reason, tests = 'unavailable routing evidence: full verification required', None
        try:
            jobs = {job: True for job in job_names(load_config(root))}
        except (ValueError, OSError):
            pass
    count, matrix = shard_plan(tests, total)
    flags = {**jobs, 'tests': 'full' if tests is None else ' '.join(tests), 'shard_total': count,
             'matrix': json.dumps(matrix, separators=(',', ':')), 'reason': reason}
    return flags, jobs, reason


def main():
    flags, jobs, reason = decide(os.environ)
    out = os.environ.get('GITHUB_OUTPUT')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    lines = [k + '=' + (str(v).lower() if isinstance(v, bool) else str(v)) for k, v in flags.items()]
    text = 'Routing: ' + reason + ' (work: ' + ', '.join(k for k, v in jobs.items() if v) + ')\n'
    if out:
        with open(out, 'a') as stream:
            stream.write('\n'.join(lines) + '\n')
    else:
        print('\n'.join(lines))
    if summary:
        with open(summary, 'a') as stream:
            stream.write(text)
    print(text, end='')


if __name__ == '__main__':
    main()
