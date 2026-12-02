"""Split test files into deterministic shards; every file lands in exactly one shard.

Language-agnostic: it only sees file names and sizes. Greedy largest-file-first
by size (ties by name) so heavy files spread across shards.
"""
import os
from pathlib import Path
import re

from ci_affected import load_config

# Paths end up unquoted in a shell command: reject anything but plain path characters.
SAFE_PATH = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_./-]*')


def all_test_files(config, root='.'):
    tests = config['tests_dir'].strip('/')
    found = Path(root).glob(f'{tests}/**/{config["test_glob"]}')
    return sorted(p.relative_to(root).as_posix() for p in found if p.is_file())


def partition(files, total, root='.'):
    sized = sorted(set(files), key=lambda f: (-(Path(root) / f).stat().st_size, f))
    load, shards = [0] * total, [[] for _ in range(total)]
    for name in sized:
        target = load.index(min(load))
        shards[target].append(name)
        load[target] += max((Path(root) / name).stat().st_size, 1)
    return [sorted(s) for s in shards]


def select(selection, shard, total, config, root='.'):
    """Files for one 1-based shard; selection is 'full' or a space-separated list of test files."""
    if not 1 <= shard <= total:
        raise ValueError('shard outside range')
    files = all_test_files(config, root) if selection == 'full' else selection.split()
    if not all(SAFE_PATH.fullmatch(f) and '..' not in f for f in files):
        raise ValueError('unsupported test file name')
    return partition(files, total, root)[shard - 1]


def main():
    shard, total = int(os.environ['SHARD_INDEX']), int(os.environ['SHARD_TOTAL'])
    files = select(os.environ['SUITE_TESTS'], shard, total, load_config())
    line = 'tests=' + ' '.join(files) + '\nempty=' + str(not files).lower() + '\n'
    if os.environ.get('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
            stream.write(line)
    print(f'Shard {shard}/{total}: {len(files)} test files')


if __name__ == '__main__':
    main()
