---
name: proxmox-debug
disable-model-invocation: true
description: >-
  Debug Proxmox VE node/cluster incidents — hangs/freezes, unexpected
  reboots, lost quorum, corosync errors, "node went down / cluster hung",
  "no load in history", slow/unresponsive nodes. Use when investigating WHY
  a Proxmox node froze, rebooted, or lost quorum, or for a health check
  after an incident. Encodes a general methodology plus common hardware/
  config gotchas — substitute your own topology for the placeholders below.
---

# Proxmox debugging playbook

> Substitute your own node names, IPs, and hardware for every placeholder
> (`<node>`, `HOST_IP`, `<N> cores / <M> GB`) — keep a per-cluster notes doc
> (e.g. `docs/pve-stability-notes.md`) with topology and incident history,
> and read it first before diagnosing.

## Access & safety

- SSH by key as root: `ssh root@HOST_IP` (per node). Nodes on the same LAN
  subnet are often reachable even if an edge router/firewall VM is down.
- Prefix remote commands with `LC_ALL=C` to suppress locale spam from
  `pvecm`/`ha-manager`.
- Document your own node roster and roles, e.g.: "`<node-A>` = <hardware>,
  <RAM>, <storage> (PVE <version>) — hosts <what's on it, e.g. router VM +
  all containers>. `<node-B>` = <hardware>, <RAM>, <storage> — <role>."
- **If one node hosts your router/firewall VM AND all your containers**,
  rebooting it drops LAN/internet for a couple minutes and takes everything
  down with it. **Confirm with the user before any reboot or prod-mutating
  change** on a node like that. A node running nothing important is safe to
  reboot without asking.
- Diagnosis (reading logs) is always safe; mutations (grub/bootloader
  config, apt, repos, reboots) need explicit user OK on the exact change.
- Never leave `*.bak` files in `/etc/apt/sources.list.d/` — the Proxmox UI's
  parser can error on them ("Fatal parsing error"). Back stale files up to
  `/root/` instead of leaving them alongside the real config.

## Step 1 — Triage: did it reboot, and was it clean?

```bash
uptime; uptime -s                       # short uptime => it rebooted
journalctl --list-boots | tail -5        # boot timeline
journalctl -b 0 -o short-iso | head -25  # how the current boot came up
journalctl -b -1 -o short-iso | tail -60 # END of previous boot = the death
```
- **Journal cuts off mid-line, no `systemd: Shutting down` / `Reached target
  Shutdown`** → unclean: hard lockup, power loss, or a hard reset/fence. (A
  clean reboot has explicit shutdown markers.)
- Note the exact timestamp of the last line — that's when it died (or when
  the journal could last flush).

## Step 2 — Cross-check from the OTHER node (independent timing)

The frozen node can't log its own death; a peer node can, if you have one.
On the surviving node:

```bash
journalctl --since '<HH:MM before>' --until '<HH:MM after>' -o short-iso \
  | grep -iE 'corosync|quorum|knet|totem|link|token|retransmit|pve-ha|watchdog|fence'
```
- `link ... is down` + `Token has not been received` + `lost quorum` ⇒ the
  moment the node actually dropped off the network.
- **Gap between "journal stopped" (node) and "link down" (peer)**: if the
  disk/journal died well before the network did, the **I/O subsystem hung
  first** (suspect NVMe/storage).

## Step 3 — Classify the failure (grep previous boot kernel log)

```bash
journalctl -b -1 -k -o short-iso | grep -iE \
 'out of memory|oom-kill|blocked for more than|soft lockup|hard lockup|rcu|call trace|machine check|mce:|edac|hardware error|thermal|critical temp|nvme|ata[0-9]|i/o error|zfs|txg_sync|panic|protection fault|watchdog'
```
- **Empty** → silent hard lockup (no logged cause). Common on some
  consumer-grade mini-PC hardware.
- OOM-killer lines → memory pressure. `call trace`/`BUG:` → kernel bug.
  `mce:`/`Hardware Error` → CPU/RAM hardware fault. `blocked for more than
  120s` → I/O hang.

## Step 4 — Hardware & config survey

```bash
dmidecode -s system-product-name; dmidecode -s bios-version; dmidecode -s bios-release-date
grep -m1 'model name' /proc/cpuinfo; nproc
dmidecode -t memory | grep -iE 'Size:|Speed:|Type:|Error Correction'   # ECC?
cat /proc/cmdline                                                       # c-state/APST tweaks present?
cat /sys/module/nvme_core/parameters/default_ps_max_latency_us          # NVMe APST (100000=on, 0=off)
sensors 2>/dev/null | grep -iE 'Package|Core'                           # temps (needs lm-sensors)
ras-mc-ctl --error-count                                                # EDAC RAM/CPU errors (needs rasdaemon)
journalctl -k -b 0 | grep -i microcode                                  # microcode revision
free -h; zpool status -x 2>/dev/null; smartctl -H /dev/nvme0
```

## Cluster / quorum checks

```bash
pvecm status        # Quorate? Nodes? votes
pvecm nodes
ha-manager status   # active HA resources arm the watchdog → can self-fence on quorum loss
systemctl is-active corosync pve-cluster pvestatd watchdog-mux
```

Know your own cluster's quorum shape before an incident, e.g.: a 2-node
cluster with `two_node: 1` keeps a lone surviving node quorate/writable when
its peer is down, but with **no QDevice**, a both-nodes-up network partition
risks split-brain. Running guests generally keep running through a quorum
change — verify this matches your setup rather than assuming it.

## Known gotchas (generalize these to your own hardware)

- **A software watchdog (softdog) can't recover a hard lockup** — it freezes
  along with the kernel. Without out-of-band management (IPMI/iDRAC/iLO/etc)
  on the affected box, a hard lockup needs a manual power-cycle.
- **Consumer mini-PC silent freezes** are usually one of: NVMe APST (Active
  State Power Management), deep C-states, a flaky microcode revision, or bad
  non-ECC RAM. Fixes in order of confidence:
  - NVMe APST off: add `nvme_core.default_ps_max_latency_us=0` to your
    bootloader's kernel cmdline, refresh the bootloader config, reboot.
  - C-states: `intel_idle.max_cstate=1` (only if deep C-states are exposed
    and in use — check `cat /proc/cmdline` and your CPU vendor first).
  - `apt full-upgrade` to pull a newer microcode package + kernel.
  - Last resort: an offline `memtest86+` run, or a BIOS/firmware update.
- If a node does hardware passthrough (e.g. a NIC or GPU passed to a router
  VM), keep the required IOMMU kernel params (`amd_iommu=on iommu=pt` or
  Intel equivalent) in that node's cmdline — and know whether your
  bootloader is grub or systemd-boot before you edit anything (the edit
  command differs: `update-grub` vs `proxmox-boot-tool refresh` after
  editing `/etc/kernel/cmdline`).

## Upgrade procedure (when authorized)

1. Confirm repos are on the free/no-subscription channel if that's your
   setup (`pve-no-subscription`, `ceph ... no-subscription`); disable
   enterprise repos if you don't have a subscription.
2. `apt-get update && apt-get -y -o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" dist-upgrade`
3. Reboot **one node at a time** (never all at once — that's a total
   cluster outage). Reboot a non-router/empty node first, verify it rejoins
   quorum, then proceed to any node carrying critical services.
4. After each reboot verify: `uname -r`, `pveversion`, `pvecm status`
   Quorate, all expected guests running (`qm list`/`pct list`), NVMe APST
   state, microcode revision bumped, `journalctl -k -b 0 -p err`.

## Observability

- If you run Netdata (or similar) per node, note each node's URL/port and
  whether it's installed — a fresh/newly-joined node often lacks it until
  you set it up, which matters when you need pre-incident graphs.
- Likewise for `rasdaemon` (EDAC) and `lm-sensors` — track which nodes have
  them installed so you know where hardware-error/thermal history exists.
