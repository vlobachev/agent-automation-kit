# release-gitops pack notes (for the installer)

Optional. Assumes a container registry and a pin-file based puller. Other deploy
targets should replace the `pin-dev` and `promote` jobs.

## Files

- `files/.github/workflows/release.yml.tmpl` - image build once, dev pin, gated promote, verify
- `files/scripts/release_cut.sh` - next semver, dry run by default, `--apply` to publish
- `files/scripts/release_pin.sh` - idempotent pin write with ancestry and push-race handling
- `files/scripts/verify_version.sh` - poll `HEALTH_ENDPOINT` for the expected sha
- `files/docs/release.md.tmpl` - the flow and the human approval point

The scripts are plain (not `.tmpl`); the workflow passes `PIN_FILE`, `HEALTH_ENDPOINT` and the bot identity via env.

## Answer keys

Used from DESIGN-v2.md: `DEFAULT_BRANCH RUNNER_LABEL CI_JOB_MINUTES HEALTH_ENDPOINT`.

Not in DESIGN-v2.md (installer must ask when this pack is chosen):
- `REGISTRY_HOST` - registry host name, e.g. `registry.example.com`
- `IMAGE_NAME` - image path, e.g. `acme/example-app`
- `PIN_FILE` - production pin file path, e.g. `deploy/image-prod.yaml`
- `DEV_PIN_FILE` - dev pin file path, e.g. `deploy/image-dev.yaml`

Repo secrets/variables (names only, set by the human): secrets `REGISTRY_USER`,
`REGISTRY_PASSWORD`, `RELEASE_PUSH_TOKEN`; variables `RELEASE_BOT_NAME`, `RELEASE_BOT_EMAIL`.

## Post-install steps

1. Create environment `production` with required reviewers (the human approval gate).
2. Add the secrets/variables above; allow the push token to bypass default-branch protection for pin commits.
3. Commit the two pin files in the documented 3-key shape before the first run.
4. Optional: add `scripts/release_gate.sh <sha>` (exit non-zero to refuse a release).
5. Pin actions in `release.yml` to commit SHAs; the `ci` workflow must keep the name `ci` (the trigger names it).
6. Pair with `ci-tiers` (its `ci.yml` ignores the pin files to prevent loops).
