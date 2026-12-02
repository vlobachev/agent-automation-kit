"""Tests for the CI routing scripts (stdlib unittest, no network)."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))

import ci_affected  # noqa: E402
import ci_route  # noqa: E402
import ci_shard  # noqa: E402


def write(root, rel, text=''):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.addCleanup(self.tmp.cleanup)
        write(self.root, 'src/pkg/__init__.py')
        write(self.root, 'src/pkg/core.py', 'X = 1\n')
        write(self.root, 'src/pkg/util.py', 'from pkg import core\n')
        write(self.root, 'src/pkg/app.py', 'from pkg import util, core\n')
        write(self.root, 'src/pkg/data.json', '{}')
        write(self.root, 'src/pkg/loader.py', 'NAME = "data.json"\n')
        write(self.root, 'tests/test_core.py', 'from pkg import core\n')
        write(self.root, 'tests/test_util.py', 'import pkg.util\n')
        write(self.root, 'tests/test_app.py', 'from pkg.app import x\n')
        write(self.root, 'tests/test_loader.py', 'from pkg import loader\n')
        write(self.root, 'tests/test_smoke.py', 'pass\n')
        write(self.root, '.kit/ci.json', json.dumps({
            'src_dir': 'src', 'tests_dir': 'tests', 'hub_modules': ['pkg.app'],
            'smoke': ['tests/test_smoke.py'], 'inert_globs': {'lint': ['docs/*'], 'test': ['docs/*']}}))
        self.config = ci_affected.load_config(self.root)

    def affected(self, *changed):
        return ci_affected.affected(list(changed), self.root, self.config)


class SelectionTests(Repo):
    def test_leaf_change_selects_importers_and_smoke(self):
        got = self.affected('src/pkg/core.py')
        # test_app only reaches core through the hub module, which is not expanded.
        self.assertEqual(got, ['tests/test_core.py', 'tests/test_smoke.py', 'tests/test_util.py'])

    def test_hub_is_selected_but_not_expanded(self):
        got = self.affected('src/pkg/app.py')
        self.assertEqual(got, ['tests/test_app.py', 'tests/test_smoke.py'])

    def test_unrelated_module_selects_only_smoke_and_own_tests(self):
        write(self.root, 'src/pkg/lonely.py', 'pass\n')
        self.assertEqual(self.affected('src/pkg/lonely.py'), ['tests/test_smoke.py'])

    def test_changed_test_file_selects_itself(self):
        self.assertIn('tests/test_util.py', self.affected('tests/test_util.py'))

    def test_data_file_selects_python_that_names_it(self):
        self.assertEqual(self.affected('src/pkg/data.json'), ['tests/test_loader.py', 'tests/test_smoke.py'])

    def test_deleted_module_still_selects_its_importers(self):
        os.remove(Path(self.root, 'src/pkg/util.py'))
        write(self.root, 'tests/test_util.py', 'import pkg.util\n')
        self.assertIn('tests/test_util.py', self.affected('src/pkg/util.py'))

    def test_docs_alongside_code_do_not_force_full(self):
        self.assertIsNotNone(self.affected('src/pkg/core.py', 'docs/a.md', 'README.md'))


class FailClosedTests(Repo):
    def test_empty_diff(self):
        self.assertIsNone(self.affected())

    def test_unknown_path(self):
        self.assertIsNone(self.affected('src/pkg/core.py', 'ops/thing.sh'))

    def test_full_trigger_globs(self):
        for path in ('tests/conftest.py', 'requirements.txt', 'poetry.lock', 'Dockerfile',
                     '.github/workflows/ci.yml', 'scripts/ci_route.py', '.kit/ci.json'):
            self.assertIsNone(self.affected(path), path)

    def test_configured_full_trigger(self):
        self.config['full_triggers'] = ['migrations/*']
        self.assertIsNone(self.affected('migrations/001.sql'))

    def test_unparsable_source(self):
        write(self.root, 'src/pkg/broken.py', 'def (:\n')
        self.assertIsNone(self.affected('src/pkg/core.py'))

    def test_data_file_nobody_mentions(self):
        write(self.root, 'src/pkg/orphan.bin', 'x')
        self.assertIsNone(self.affected('src/pkg/orphan.bin'))

    def test_malformed_config(self):
        write(self.root, '.kit/ci.json', '{not json')
        with self.assertRaises(ValueError):
            ci_affected.load_config(self.root)
        write(self.root, '.kit/ci.json', json.dumps({'smoke': 'tests/a.py'}))
        with self.assertRaises(ValueError):
            ci_affected.load_config(self.root)


class RouteTests(Repo):
    def event(self, labels=()):
        return {'pull_request': {'labels': [{'name': n} for n in labels],
                                 'base': {'sha': 'a' * 40}, 'head': {'sha': 'b' * 40}}}

    def env(self, name, event, total=2):
        path = Path(self.root, 'event.json')
        path.write_text(event if isinstance(event, str) else json.dumps(event))
        return {'GITHUB_EVENT_NAME': name, 'GITHUB_EVENT_PATH': str(path), 'SHARD_TOTAL': str(total)}

    def decide(self, env, changed):
        return ci_route.decide(env, diff=lambda _event: changed, root=self.root)[0]

    def test_pr_selects_affected(self):
        flags = self.decide(self.env('pull_request', self.event()), ['src/pkg/core.py'])
        self.assertEqual(flags['test'], True)
        self.assertNotEqual(flags['tests'], 'full')
        self.assertEqual(flags['shard_total'], 2)

    def test_docs_only_skips_everything(self):
        flags = self.decide(self.env('pull_request', self.event()), ['docs/a.md'])
        self.assertFalse(flags['test'])
        self.assertFalse(flags['lint'])

    def test_non_pr_and_label_run_full(self):
        for name, event in (('push', {}), ('schedule', {}), ('merge_group', {}),
                            ('pull_request', self.event(['full-ci']))):
            flags = self.decide(self.env(name, event), ['docs/a.md'])
            self.assertEqual(flags['tests'], 'full', name)
            self.assertTrue(flags['test'] and flags['lint'], name)

    def test_malformed_event_fails_closed(self):
        flags = self.decide(self.env('pull_request', '{broken'), ['docs/a.md'])
        self.assertEqual(flags['tests'], 'full')
        self.assertTrue(flags['test'] and flags['lint'])

    def test_missing_event_name_fails_closed(self):
        flags = ci_route.decide({'SHARD_TOTAL': '2'}, root=self.root)[0]
        self.assertEqual(flags['tests'], 'full')

    def test_diff_failure_fails_closed(self):
        def boom(_event):
            raise OSError('no git')
        flags = ci_route.decide(self.env('pull_request', self.event()), diff=boom, root=self.root)[0]
        self.assertEqual(flags['tests'], 'full')

    def test_empty_diff_fails_closed(self):
        flags = self.decide(self.env('pull_request', self.event()), [])
        self.assertEqual(flags['tests'], 'full')

    def test_malformed_config_fails_closed(self):
        write(self.root, '.kit/ci.json', '[]')
        flags = self.decide(self.env('pull_request', self.event()), ['docs/a.md'])
        self.assertEqual(flags['tests'], 'full')
        self.assertTrue(flags['test'] and flags['lint'])

    def test_matrix_never_exceeds_file_count(self):
        count, matrix = ci_route.shard_plan(['tests/test_a.py'], 4)
        self.assertEqual((count, matrix), (1, {'shard': [1]}))
        self.assertEqual(ci_route.shard_plan(None, 4)[0], 4)


class ShardTests(Repo):
    def setUp(self):
        super().setUp()
        for index, size in enumerate((900, 700, 500, 300, 200, 100, 50, 10)):
            write(self.root, f'tests/test_big{index}.py', '#' * size)

    def shards(self, total):
        return [ci_shard.select('full', i, total, self.config, self.root) for i in range(1, total + 1)]

    def test_every_file_in_exactly_one_shard(self):
        every = ci_shard.all_test_files(self.config, self.root)
        flat = [f for shard in self.shards(3) for f in shard]
        self.assertEqual(sorted(flat), every)
        self.assertEqual(len(flat), len(set(flat)))

    def test_deterministic(self):
        self.assertEqual(self.shards(3), self.shards(3))

    def test_balanced(self):
        loads = [sum(Path(self.root, f).stat().st_size for f in shard) for shard in self.shards(3)]
        self.assertLess(max(loads) - min(loads), 900)

    def test_selection_list_is_partitioned(self):
        picked = 'tests/test_big0.py tests/test_big1.py tests/test_big2.py'
        parts = [ci_shard.select(picked, i, 2, self.config, self.root) for i in (1, 2)]
        self.assertEqual(sorted(parts[0] + parts[1]), picked.split())

    def test_rejects_bad_input(self):
        with self.assertRaises(ValueError):
            ci_shard.select('full', 0, 2, self.config, self.root)
        with self.assertRaises(ValueError):
            ci_shard.select('tests/a.py; rm -rf x', 1, 2, self.config, self.root)
        with self.assertRaises(ValueError):
            ci_shard.select('../x.py', 1, 2, self.config, self.root)


if __name__ == '__main__':
    unittest.main()
