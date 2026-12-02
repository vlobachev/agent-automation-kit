---
name: prod-debug
description: >
  Method for diagnosing a live production or staging issue: high load, 5xx
  errors, hung or runaway workers, a deploy gone wrong, "the site is slow".
  Use when something running in containers or on a VM misbehaves and you need
  a repeatable triage order, bounded log reads, and a record of how to reach
  the environment.
---

# Production Debugging

## 1. Record access channels first

Before an incident, write down (in the project's own docs) how each environment is reached.
Use `<HOST>`, `<USER>`, `<CONTAINER>` as placeholders here; real values belong in the project's own docs.

| Channel | Used for | Document |
|---------|----------|----------|
| SSH (`ssh <USER>@<HOST>`) | Read-only diagnosis: processes, logs, container state | key location, jump host if any |
| Deploy platform CLI/API | Deploys, env var changes, restarts | where the token lives, how to refresh it when it expires |
| Metrics / log UI | Trends, history | URL, who has access |

Diagnose over SSH; change configuration through the deploy platform so the change survives the next deploy.
Never edit running containers by hand and call it fixed.

## 2. Triage ladder

Work top to bottom. Stop at the first rung that explains the symptom.

1. **Is it up?**
   - `curl -sS -o /dev/null -w '%{http_code} %{time_total}s\n' <HEALTH_URL>`
   - `docker ps --format 'table {{.Names}}\t{{.Status}}'` — look for restarting or unhealthy containers.
2. **Resource saturation.**
   - `uptime` and `nproc` — load average versus core count.
   - `free -m`, `df -h`, `df -i` — memory, disk, inodes.
   - `docker stats --no-stream` — which container is hot.
   - `ps aux --sort=-%cpu | head -15` — which process inside it.
3. **Recent change.**
   - When did the symptom start versus the last deploy or config change?
   - `docker inspect <CONTAINER> --format '{{.Created}} {{.Config.Image}}'`
   - Compare against the deploy platform's deployment history.
4. **Logs, bounded.**
   - `docker logs --since 15m --tail 200 <CONTAINER>`
   - Filter: `docker logs --since 15m <CONTAINER> 2>&1 | grep -iE 'error|exception|timeout|killed' | tail -50`
   - Never run unbounded `docker logs -f` or `cat` on a large log without `--tail` / `head` / `tail`.
   - Check the kernel too: `dmesg -T | grep -iE 'oom|killed process' | tail`.
5. **Dependencies.**
   - Database: connection count, slow or blocked queries (see `postgres-ops`).
   - Cache and queue: reachable, memory not full, queue depth not growing.
   - Third-party APIs: timeouts and rate-limit responses in the logs.
   - Network: `curl` from inside the container to each dependency, not only from the host.

## 3. Trap: containers see the host CPU count

A container without a CPU limit reports the host's core count to the runtime
(`os.cpu_count()`, `Runtime.availableProcessors()`, `nproc` in some setups).
Any pool or worker count derived from that number over-subscribes the CPU quota
the container actually gets, producing thrash, memory blowup and slow requests
that look like a load problem.

- Set pool and worker sizes explicitly from configuration (an env var), not from the detected CPU count.
- Compare `docker inspect <CONTAINER> --format '{{.HostConfig.NanoCpus}} {{.HostConfig.Memory}}'` with the number of worker processes you see in `ps`.
- Several containers on one host each sizing themselves to all cores multiply the problem.
- Prefer a modest explicit default and raise it with measurements.

## 4. Other common causes

- **Memory pressure:** a growing container RSS followed by OOM kills; check `docker inspect <CONTAINER> --format '{{.State.OOMKilled}}'`.
- **Connection exhaustion:** each worker holding its own database pool; total connections exceed the database limit.
- **Stuck background job:** one job type consuming all workers; inspect the queue by job type.
- **Disk full:** container logs or temp files; `docker system df`, `du -xh /var/lib/docker --max-depth=1 | sort -h | tail`.
- **Bad deploy:** failing health check loops; compare the running image tag to the intended one.

## 5. Closing out

- State the root cause as a mechanism, not a symptom.
- Make the fix through the deploy platform or code, not by hand on the host.
- Add a metric, alert or limit that would have caught it earlier.
- Platform-specific detail: see `coolify-debug` for the control plane and `proxmox-debug` for the hypervisor.
