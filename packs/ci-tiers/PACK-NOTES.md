# ci-tiers pack notes (for the installer)

Core CI skeleton lives in `template/.github/workflows/ci.yml.tmpl`; this pack adds
the routing scripts it calls (`route` job and shard step). Without the pack the
workflow cannot run, so install the pack whenever `CI_PROVIDER=github`.

## Files

- `files/scripts/ci_route.py` - decides jobs and affected tests, fails closed to the full suite
- `files/scripts/ci_affected.py` - Python AST import-graph selection, `.kit/ci.json` loader
- `files/scripts/ci_shard.py` - deterministic greedy size-balanced sharding
- `files/.kit/ci.json.tmpl` - routing config (rendered)
- `files/tests/test_ci_tiers.py` - unittest suite; `python3 -m unittest discover -s packs/ci-tiers/files/tests`

## Answer keys

Used: `SRC_DIR TESTS_DIR` (ci.json); the workflow also uses `DEFAULT_BRANCH RUNNER_LABEL
SHARDS CI_JOB_MINUTES INSTALL_CMD TEST_CMD LINT_CMD LANG_PRIMARY DEPLOY_TARGET`.

Not in DESIGN-v2.md:
- `PIN_FILE`, `DEV_PIN_FILE` - referenced by `ci.yml.tmpl` only inside `{{#if DEPLOY_TARGET=gitops}}`
  (renderer must not evaluate untaken branches). Both come from the release-gitops pack.

Constraints on answers:
- `CI_JOB_MINUTES` must be clamped to 1..10 by the installer.
- `RUNNER_LABEL` is a YAML value: `ubuntu-latest` or a flow list such as `[self-hosted, linux, x64]`.
  Only the exact value `ubuntu-latest` disables the fork guard.
- `TEST_CMD` must accept test file paths as trailing arguments (the shard files are appended).
- `SHARDS` is the maximum; route starts fewer shards for small selections.

## Post-install steps

1. Review `.kit/ci.json`: set `hub_modules`, `smoke`, extra `full_triggers`, per-job `inert_globs`.
   Non-Python projects: set `test_glob` to the test file pattern and use a different selector
   (see the docstring of `ci_affected.py`), or leave every change on the full suite.
2. Pin each action in `ci.yml` to a commit SHA.
3. Repo settings: branch protection / ruleset requires only the status check `required`
   (shown as "ci / required"), with "require branches to be up to date" (strict) or a merge queue;
   the merge queue needs the `merge_group` trigger, which the workflow already has.
4. Create the `full-ci` label.
5. A skipped required job counts as passing on GitHub; that is why `required` always runs on a hosted runner and
   fails when `route` did not succeed (for example a fork PR on a self-hosted runner).
