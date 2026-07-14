---
name: prod-debug
disable-model-invocation: true
description: >
  Use when diagnosing a live production (or dev-environment) issue on your app —
  high load, 500s, hung/runaway workers, a deploy gone wrong, "the site is
  slow". Covers where the app actually runs, how to SSH in, docker triage
  commands, the container cpu_count() / process-pool over-subscription trap,
  and worker-count env knobs. Also covers documenting access channels
  (SSH for diagnosis, deploy-platform CLI/API for deploy/env changes) and
  refreshing an expired token. Cross-links to coolify-debug and proxmox-debug
  for platform-specific detail.
---

# Prod debugging

> Substitute your own hosts, container names, and URLs for every placeholder
> below (`PROD_HOST`, `<CT-web>`, `<node>`, etc.) — this skill documents the
> *method*, not a specific stack.

## When to invoke

Production or a dev environment is misbehaving: load-average spike, CPU
pegged, 500s, hung background jobs/workers, OOM, a deploy that won't come up.
Also when someone asks "where does this run?" or "how do I get on the box?".

## Where it runs (fill this in and memorize it)

Keep a concrete, current answer to "where does this run?" for your own stack.
Example shape (replace with your real topology):

- **All containers run on `<node>`** (`HOST_IP`, example hardware: `<N> cores /
  <M> GB`).
- **The deploy platform + the app live in `<CT-web>`**, LAN IP `PROD_HOST`,
  with a cgroup limit of `<N> cores / <M> GB` — often *less* than the host's
  full CPU count (see the cpu_count trap below). May also host an edge/CDN
  worker process, the LLM gateway, or object storage on the same box.
- **CI runners are a separate container (`<CT-runner>`, `RUNNER_HOST`)** —
  different container, **same physical host** — so a CI build storm can steal
  prod CPU and look like a prod regression.
- prod = `your-app.example.com` (`main` branch); dev = `dev.your-app.example.com`
  (`dev` branch).
- A full app stack is typically N containers per environment, e.g. an API/web
  process, one or more background workers (job/queue processing), and a
  push/streaming process (SSE/websockets). Prod + dev together may add up to
  several co-resident containers on the same host.
- **Edge front door (if you have one): the frontend may be served by an
  edge/CDN worker, NOT the app container.** If your domain is fronted by a
  Cloudflare Worker (or similar edge layer) that serves the SPA and reverse
  proxies `/api/*` to the app, triage by symptom: **SPA blank / static assets
  broken / wrong bundle → the edge/CDN layer** (check the last deploy of that
  worker, or its route config); **`/api/*` 5xx or wrong data → the app
  container** (SSH/logs, see below). Know your instant-rollback path for the
  edge layer (e.g. deleting/reverting a route so the apex falls back to a
  previous origin) before you need it under pressure.

Full host map lives in `docs/where-it-runs.md` (create your own — keep it
current; this is the single highest-leverage doc for fast incident response).

## Access channels (check all three at the start)

Three ways to reach the infra. SSH is for *diagnosis* (read/inspect); the
deploy-platform CLI/API is for *changing* deploys & env vars. Verify all three
work before you need them under pressure.

### 1. SSH — diagnosis (read/inspect), always available on LAN/VPN

```bash
ssh -i ~/.ssh/your_key root@PROD_HOST
```
Times out → you're off the LAN/VPN. Gives you root on the app container:
`docker stats/top/logs/inspect`, `uptime`, `free`, `dmesg`.

### 2. Deploy-platform CLI — deploy/env changes

If you're on Coolify specifically, see `coolify-debug` for the CLI/API
details (context config, token setup, common commands). Other platforms
(a PaaS, Kubernetes, a custom deploy script) follow the same shape: a CLI or
API that lets you list apps, read logs, set env vars, and trigger a redeploy.

### 3. Deploy-platform API — same backend the CLI and CI use

Auth is typically a bearer token read from a secrets store or CI env var —
never hardcode it, never print it, never commit it.

```bash
curl -s -H "Authorization: Bearer $DEPLOY_API_TOKEN" \
     https://your-deploy-platform.example.com/api/v1/applications | jq '.[].name'
```

### Token refresh (when CLI/API return 401)

Stored tokens expire. Minting a new token and reading a `.env` secret are
often both guarded by secret/permission policy — an agent generally *cannot*
self-refresh. Unblock path (human, ~1 min): platform UI → API tokens → create
(scope: read+write) → update the CLI context or pass the token per-call.
Until refreshed: SSH diagnosis still works; deploy/env *changes* are blocked.

## Triage runbook (in order)

```bash
H="ssh -i ~/.ssh/your_key root@PROD_HOST"
$H 'uptime'                                                   # rising or falling? 1m<15m == subsiding
$H 'free -h; dmesg -T | grep -i oom | tail'                  # memory / OOM
$H 'docker stats --no-stream --format "{{.CPUPerc}} {{.Name}}" | sort -rh | head -10'
$H 'docker top <name>'                                        # what it runs — app images often have NO `ps`
$H 'docker inspect --format "{{index .Config.Labels \"deploy.projectName\"}} / {{index .Config.Labels \"deploy.environmentName\"}}" <name>'
$H 'docker logs <name> --since <ISO-timestamp> 2>&1 | tail -80'
```

## Known traps

1. **Container `cpu_count()` lies.** Inside an LXC/container,
   `os.cpu_count()` typically returns the **host's** total thread count, not
   the container's cgroup CPU limit. Any code that sizes a worker/process
   pool off `cpu_count()` (e.g. `ProcessPoolExecutor(max_workers=cpu_count()//2)`)
   will over-subscribe the real limit and can drive load through the roof.
   This is a generic container trap, not specific to any one incident — watch
   for it any time a job/worker pool's size scales with `os.cpu_count()`.
   - **Mitigation:** set explicit worker-count env vars (see below) and
     redeploy — don't rely on auto-detection.
   - **Code fix:** make worker sizing cgroup-aware — read
     `/sys/fs/cgroup/cpu.max`, or fall back to `len(os.sched_getaffinity(0))`
     which respects cgroup CPU affinity where `cpu_count()` does not.
2. **Background jobs can leak workers.** A job runner that calls
   `shutdown(wait=False)` (or equivalent) without terminating hung children
   will leave orphaned processes pegging a core until the container restarts.
   Spot it with `docker top <c> | grep -i fork` (or your runtime's
   multiprocessing marker); reap by restarting the container.
3. **No `ps` in app containers.** Use `docker top <name>` from the host
   instead of trying to exec into a minimal image.
4. **Shared host.** A CI runner container and the prod app container sharing
   a physical host means a CI build storm can look exactly like a prod
   regression. Check `docker stats` on both containers if the cause isn't
   obvious.

## Worker-count env knobs

Keep a table like this current for your own app — the point is to have
*explicit, safe caps* rather than relying on runtime auto-detection:

| Env | Module | Container default | Safe cap |
|---|---|---|---|
| `APP_WORKER_COUNT` | (your job/queue module) | `cpu_count()//2` (unsafe) | `<N>` (explicit) |
| `APP_SCAN_WORKERS` | (your background-scan module) | `min(cpu-2, N)` | `<N>` (explicit) |

### Setting an env var on the deploy platform

Env vars are usually stored by the deploy platform and injected **on
deploy** — a plain `docker restart` typically does NOT pick up new values.
Requires a valid API token (see Access channels above). Set per-environment:
prod and dev separately if both run the same heavy job.

```bash
# 1. find the application id/uuid
<deploy-cli> app list --format json | jq '.[] | {name, uuid}'

# 2. add/update the env var (CLI)
<deploy-cli> app env set <APP_UUID> --key APP_WORKER_COUNT --value 3

# …or raw API:
curl -s -X POST -H "Authorization: Bearer $DEPLOY_API_TOKEN" \
     -H 'Content-Type: application/json' \
     -d '{"key":"APP_WORKER_COUNT","value":"3","is_preview":false}' \
     https://your-deploy-platform.example.com/api/v1/applications/<APP_UUID>/envs

# 3. redeploy so the container restarts with the new env
<deploy-cli> app deploy <APP_UUID>
```

A redeploy briefly restarts the container (user-facing on prod). Setting the
var without an immediate redeploy lets it take effect on the next natural
deploy — choose based on urgency. To revert: delete the env var and redeploy.

## After diagnosing

- File a `ready` issue in your task pool for any code-level root cause,
  per your project's task-pool convention — before or while fixing.
- Prod promotion (dev → main) is often human-approved by design in many
  setups; don't self-merge it unless your project's rules say otherwise.
- Full topology + deploy/rollback detail: `docs/where-it-runs.md`.
- Platform-specific deep dives: see `coolify-debug` (Coolify) and
  `proxmox-debug` (Proxmox host/cluster issues underneath the containers).
