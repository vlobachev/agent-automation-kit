"""Select the test files a change can affect; None means "run the full suite".

Selection is a static import graph built with the Python AST. Config comes from
`.kit/ci.json` (see load_config). Anything the analysis cannot explain falls
back to the full suite: unknown paths, unparsable sources, an empty diff.

Pluggable selectors for other languages: this module is the Python selector.
To support another language, provide a module exposing the same function,
`affected(changed, root, config) -> sorted list of test files | None`, and call
it from ci_route.py instead. Keep the contract: return None whenever unsure.
"""
import ast
import fnmatch
import json
from pathlib import Path
import re

# A change to any of these can alter every test or the suite itself; always on.
BASELINE_FULL = ('*conftest.py', '*requirements*.txt', 'pyproject.toml', 'setup.cfg', 'setup.py',
                 'pytest.ini', 'tox.ini', '*.lock', '*lock.json', '*lock.yaml', '*Dockerfile*',
                 '.dockerignore', '.github/*', '.kit/*', 'scripts/ci_*')
DEFAULTS = {
    'src_dir': 'src',
    'tests_dir': 'tests',
    'test_glob': 'test_*.py',
    'import_roots': None,
    'hub_modules': [],
    'smoke': [],
    'full_triggers': [],
    'inert_globs': {'lint': ['docs/*'], 'test': ['docs/*']},
    'full_label': 'full-ci',
}


def load_config(root='.', path='.kit/ci.json'):
    """Read the config; a missing file means defaults, a malformed one raises ValueError."""
    config = json.loads(json.dumps(DEFAULTS))
    file = Path(root) / path
    if file.exists():
        try:
            loaded = json.loads(file.read_text())
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError('unreadable CI config') from error
        if not isinstance(loaded, dict):
            raise ValueError('CI config must be an object')
        config.update(loaded)
    for key in ('hub_modules', 'smoke', 'full_triggers'):
        if not isinstance(config[key], list) or not all(isinstance(v, str) for v in config[key]):
            raise ValueError(f'{key} must be a list of strings')
    inert = config['inert_globs']
    if not isinstance(inert, dict) or not all(
            isinstance(v, list) and all(isinstance(g, str) for g in v) for v in inert.values()):
        raise ValueError('inert_globs must map job names to glob lists')
    for key in ('src_dir', 'tests_dir', 'test_glob', 'full_label'):
        if not isinstance(config[key], str) or not config[key]:
            raise ValueError(f'{key} must be a non-empty string')
    return config


def matches(path, patterns):
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns)


def import_roots(config, root):
    """Directories that python imports resolve from: explicit, else the repo root plus a src-layout dir."""
    if config['import_roots'] is not None:
        return sorted({r.strip('/') or '.' for r in config['import_roots']}, key=lambda r: -len(r))
    roots = {'.'}
    src = config['src_dir'].strip('/')
    if src not in ('', '.') and (Path(root) / src).is_dir() and not (Path(root) / src / '__init__.py').exists():
        roots.add(src)
    return sorted(roots, key=lambda r: -len(r))


def sources(root, config):
    found = {}
    src, tests = config['src_dir'].strip('/'), config['tests_dir'].strip('/')
    for pattern in (f'{src}/**/*.py', f'{tests}/*.py'):
        for path in sorted(Path(root).glob(pattern)):
            if path.is_file():
                found[path.relative_to(root).as_posix()] = path
    return found


def module_name(path, roots):
    for base in roots:
        prefix = '' if base == '.' else base + '/'
        if path.startswith(prefix):
            path = path[len(prefix):]
            break
    stem = path[:-3].replace('/', '.')
    return stem[:-9] if stem.endswith('.__init__') else stem


def resolve(parts, names):
    """Candidate module names for a dotted reference, longest first."""
    return [name for name in ('.'.join(parts[:i]) for i in range(len(parts), 0, -1)) if name in names]


def references(path, tree, names, roots, tests_pkg, dynamic):
    mod = module_name(path, roots)
    package = mod.split('.') if path.endswith('__init__.py') else mod.split('.')[:-1]
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.update(resolve(alias.name.split('.'), names))
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            parts = base + (node.module.split('.') if node.module else [])
            hits = resolve(parts, names) if parts else []
            for alias in node.names:
                hits += resolve(parts + [alias.name], names)
            if not hits and node.level == 0 and node.module and tests_pkg:
                # Test helpers are often imported bare because the tests dir is on sys.path.
                parts = [tests_pkg] + parts
                hits = resolve(parts, names) + [h for a in node.names for h in resolve(parts + [a.name], names)]
            found.update(hits)
        elif dynamic and isinstance(node, ast.Constant) and isinstance(node.value, str):
            for text in dynamic.findall(node.value):
                found.update(resolve(text.split('.'), names))
    found.discard(mod)
    return found


def importers(files, deleted, roots, config):
    names = {module_name(path, roots): path for path in (*files, *deleted)}
    tests_pkg = module_name(config['tests_dir'].strip('/') + '/x.py', roots).rsplit('.', 1)[0]
    tops = sorted({name.split('.')[0] for name in names})
    dynamic = re.compile(r'(?:' + '|'.join(map(re.escape, tops)) + r')(?:\.[A-Za-z_][A-Za-z0-9_]*)+') if tops else None
    reverse = {}
    for path, handle in files.items():
        try:
            tree = ast.parse(handle.read_text())
        except (OSError, SyntaxError, UnicodeDecodeError, ValueError):
            return None
        for name in references(path, tree, names, roots, tests_pkg, dynamic):
            reverse.setdefault(name, set()).add(path)
    return names, reverse


def closure(seeds, reverse, hubs, roots):
    """Every file that transitively imports a seed; hub modules are reported but not expanded."""
    seen, queue = set(), list(seeds)
    while queue:
        name = queue.pop()
        for path in reverse.get(name, ()):
            if path not in seen:
                seen.add(path)
                if module_name(path, roots) not in hubs:
                    queue.append(module_name(path, roots))
    return seen


def plain_references(path, files):
    """Python sources that mention a non-Python input by file name; None when unreadable."""
    needle = Path(path).name
    hits = set()
    for source, handle in files.items():
        try:
            if needle in handle.read_text():
                hits.add(source)
        except (OSError, UnicodeDecodeError):
            return None
    return hits


def is_test(path, config):
    tests = config['tests_dir'].strip('/')
    return fnmatch.fnmatchcase(path, f'{tests}/{config["test_glob"]}') and path.count('/') == tests.count('/') + 1


def unobserved(path, config):
    """True for paths no test can observe (declared inert for the test job, or root-level markdown)."""
    return ('/' not in path and path.endswith('.md')) or matches(path, config['inert_globs'].get('test', []))


def affected(changed, root='.', config=None):
    config = config or load_config(root)
    if not changed or any(matches(p, (*BASELINE_FULL, *config['full_triggers'])) for p in changed):
        return None
    files = sources(root, config)
    roots = import_roots(config, root)
    deleted = [p for p in changed if p.endswith('.py') and p not in files]
    graph = importers(files, deleted, roots, config)
    if graph is None:
        return None
    _, reverse = graph
    src, tests = config['src_dir'].strip('/') + '/', config['tests_dir'].strip('/') + '/'
    selected, seeds = {p for p in config['smoke'] if p in files}, set()
    for path in changed:
        if unobserved(path, config):
            continue
        if path.endswith('.py') and (path.startswith(src) or (path.startswith(tests) and path.count('/') == tests.count('/'))):
            seeds.add(module_name(path, roots))
            stem = Path(path).stem
            selected.update(p for p in files if is_test(p, config) and Path(p).stem.startswith('test_' + stem))
            if path in files and is_test(path, config):
                selected.add(path)
        elif path.startswith((src, tests)):
            hits = plain_references(path, files)
            if not hits:
                return None
            seeds.update(module_name(hit, roots) for hit in hits)
            selected.update(hit for hit in hits if is_test(hit, config))
        else:
            return None
    hubs = set(config['hub_modules'])
    selected.update(p for p in closure(seeds, reverse, hubs, roots) if is_test(p, config))
    return sorted(p for p in selected if p in files)
