---
name: coolify-debug
disable-model-invocation: true
description: >
  Debug and operate a self-hosted Coolify instance via the coolify CLI and
  SSH. Use when deployments fail, a Coolify-managed service is down or
  misbehaving, when asked "what's wrong with Coolify", to tail deploy logs,
  restart resources, or inspect the Coolify control plane itself (proxy,
  sentinel, database, redis). Substitute your own host/IP/container names
  for the placeholders below.
---

# Coolify debugging

> Substitute your own values for every placeholder (`HOST_IP`, `<CT-web>`,
> `<node>`, `your-coolify-domain.example.com`) — the method below is generic,
> the specifics are yours to fill in.

## Where Coolify lives

- **`<CT-web>`** on a Proxmox (or other virtualization) node **`<node>`**
  (`HOST_IP` at the node level); the Coolify container/VM itself has LAN IP
  `PROD_HOST`.
- UI/API: `http://PROD_HOST:8000` on the LAN; externally
  `https://your-coolify-domain.example.com` (often behind an access-control
  proxy — CLI/API calls from inside the LAN should use the LAN URL directly).
- Control plane containers typically include: `coolify` (core,
  ghcr.io/coollabsio/coolify), `coolify-proxy` (traefik), `coolify-db`
  (postgres), `coolify-redis`, `coolify-realtime`, `coolify-sentinel`.
- Managed workloads run as containers named `<type>-<uuid>` (e.g.
  `app-<uuid>`, `worker-<uuid>`, `<service>-<uuid>`); the uuid is the Coolify
  resource uuid shown by the CLI and in UI URLs.

## CLI (preferred for debugging)

Binary: `~/.local/bin/coolify` (github.com/coollabsio/coolify-cli).

One-time setup (token: Coolify UI → Keys & Tokens → API tokens):

```bash
coolify context add <context-name> --url http://PROD_HOST:8000 --token <TOKEN>
coolify context verify          # checks connection + auth
```

Daily driver commands:

```bash
coolify server list                      # servers Coolify manages
coolify project list
coolify app list                         # apps (git-based resources)
coolify service list                     # services (compose/one-click)
coolify app get <uuid>                   # status, fqdn, last deployment
coolify deploy list                      # recent deployments
coolify deploy logs <deployment-uuid>    # WHY a deploy failed
coolify app restart|start|stop <uuid>
coolify app logs <uuid>                  # runtime logs of the app
coolify --format json …                  # machine-readable output
```

Sensitive values (env vars, tokens) are masked unless `-s/--show-sensitive`
is passed — do not use `-s` unless strictly needed, and never paste its
output into commits/issues/chat.

## SSH fallback (when the API itself is sick)

```bash
ssh root@PROD_HOST
docker ps --format '{{.Names}}\t{{.Status}}'        # what's actually running
docker logs --tail 100 coolify                       # core errors
docker logs --tail 100 coolify-proxy                 # proxy routing/TLS issues
docker logs --tail 100 <resource-uuid-container>     # a managed workload
docker exec coolify php artisan queue:work --once    # kick a stuck queue job
docker restart coolify coolify-realtime              # restart control plane only
```

Rules of thumb:

- **Deploy fails** → `coolify deploy logs <uuid>` first; most failures are
  build or env-var errors.
- **Service up but unreachable** → check `coolify-proxy` (traefik) logs and
  the resource's FQDN/labels; if there's an external tunnel/edge layer in
  front (e.g. an SSH/CDN tunnel daemon), check its status too.
- **Everything unreachable** → check the host container itself (e.g. `pct
  status <ctid>` on a Proxmox node), then the control-plane containers.
- **Shared-service specifics**: if a service (like an LLM gateway) is
  consumed by other internal tools, restarting it will briefly break their
  access — note any such fan-out dependencies for your own stack, and where
  its config lives if it's managed via GitOps.

## Hard rules

- Never print, commit, or log API tokens or env values.
- Coolify's own database is the source of truth for resource definitions —
  read-only peeking is fine, never write to it directly.
- Destructive actions (delete a resource, force-redeploy prod) — confirm
  with the resource owner first.
