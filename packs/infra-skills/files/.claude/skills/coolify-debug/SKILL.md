---
name: coolify-debug
description: >
  Method for debugging a self-hosted PaaS control plane such as Coolify. Use
  when deployments fail, an app managed by the platform is down, the reverse
  proxy misroutes traffic, or the control plane itself (its database, redis,
  proxy, UI) misbehaves.
---

# Self-Hosted PaaS Debugging (Coolify-style)

Placeholders: `<PLATFORM_HOST>` (server running the control plane), `<APP_UUID>` (application id), `<API_TOKEN>` (read from your secret store, never pasted into chat).

## 1. Decide which layer is broken

| Layer | Symptom | First check |
|-------|---------|-------------|
| Your app | App container crash-loops or returns 5xx | App logs, health check |
| Build/deploy | Deployment stuck or failed | Deployment log |
| Proxy | Wrong or no routing, certificate errors | Proxy container logs and labels |
| Control plane | UI down, jobs not running | Control plane containers, its db and redis |
| Host | Everything slow | Disk, memory, CPU (see `prod-debug`) |

## 2. Deployment failures

- List recent deployments for the app via the CLI or API, then open the failed one:
  - `coolify deploy list` / `coolify app get <APP_UUID>` (command names vary by CLI version; check `--help`).
  - API: `curl -sS -H "Authorization: Bearer $API_TOKEN" https://<PLATFORM_HOST>/api/v1/deployments`
- Read the log from the first error, not the last line. Typical causes:
  - Build: missing build-time env var, wrong base image tag, out-of-disk during image build (`docker system df`).
  - Start: health check path or port mismatch, app listening on `127.0.0.1` instead of `0.0.0.0`.
  - Pull: registry credentials expired, rate limit.
- A deploy that is "queued" forever usually means the worker is blocked: check the control plane queue (section 4).

## 3. Proxy and routing

- Find the proxy container: `docker ps --format '{{.Names}}' | grep -i proxy`.
- `docker logs --since 15m --tail 200 <PROXY_CONTAINER>` — look for certificate errors, "no such host", backend timeouts.
- Routing is driven by labels on the app container: `docker inspect <APP_CONTAINER> --format '{{json .Config.Labels}}'`. Verify the host rule matches the domain and the port label matches the port the app listens on.
- Test from the host, bypassing DNS: `curl -sS -H 'Host: <APP_DOMAIN>' http://127.0.0.1/ -o /dev/null -w '%{http_code}\n'`.
- Port conflicts: `ss -ltnp | grep -E ':80|:443'` — only the proxy should hold these.

## 4. Control plane health

- Containers: `docker ps --filter name=<PLATFORM_PREFIX> --format 'table {{.Names}}\t{{.Status}}'`.
- Its database: `docker exec <PLATFORM_DB_CONTAINER> pg_isready` and check disk space on the volume.
- Its redis: `docker exec <PLATFORM_REDIS_CONTAINER> redis-cli ping`; check memory with `redis-cli info memory`. A full or unreachable redis stalls queued deployments.
- Control plane app logs: `docker logs --since 30m --tail 300 <PLATFORM_APP_CONTAINER>`.
- After upgrading the platform, check whether a migration failed: look for migration errors at the start of the app log.

## 5. Restarts, in order of blast radius

1. Redeploy one app (platform UI/CLI).
2. Restart one app container.
3. Restart the proxy (brief outage for all apps).
4. Restart control plane containers (apps keep running, deploys pause).
5. Reboot the host (last resort; confirm containers have restart policies first).

## 6. Rules

- Make persistent changes (env vars, domains, build settings) in the platform, not on the container.
- Keep the API token in a secret store; rotate it if exposed.
- Record what was changed and why in the ticket or runbook.
