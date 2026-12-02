---
name: proxmox-debug
description: >
  Methodology for investigating why a Proxmox VE node froze, rebooted
  unexpectedly, or lost cluster quorum. Use when a node went down, the cluster
  is hung or read-only, corosync reports errors, or you need a health check
  after such an incident.
---

# Proxmox Node / Cluster Incident Debugging

Placeholders: `<NODE>` (node name), `<NODE_IP>` (e.g. `192.0.2.10`).

## 1. Establish the timeline

- Did the node reboot or hang? `uptime -s` and `last -x reboot shutdown | head` show boot times.
- A clean shutdown logs a stop sequence; a freeze or power loss shows the journal simply ending.
- Note the incident time window; everything below is read around it.

## 2. Logs across the reboot boundary

- List boots: `journalctl --list-boots`.
- Previous boot, last lines before the end: `journalctl -b -1 -e --no-pager | tail -100`.
- Errors only in that boot: `journalctl -b -1 -p err --no-pager | tail -100`.
- If `-b -1` is empty, the journal is volatile. Enable persistence: `mkdir -p /var/log/journal && systemctl restart systemd-journald`.
- A journal that ends abruptly with no shutdown messages points at a hard hang, power loss or watchdog reset, not at software.

## 3. Quorum and corosync

- `pvecm status` — look at `Quorate`, expected vs total votes.
- `corosync-cfgtool -s` — link status per node.
- `journalctl -u corosync --since '<TIME>' --no-pager | tail -100` — look for "link down", token timeouts, retransmit lists.
- Common causes: network blip or switch issue on the cluster link, a node too busy or frozen to answer, clock skew.
- A 2-node cluster has no majority when one node is down; it needs a third vote (a quorum device) for sane failover.
- Temporary recovery on a surviving node: `pvecm expected 1`. Use only when the other node is confirmed down, and revert once it is back.
- If `/etc/pve` is read-only, the node has no quorum; this is the symptom, not the cause.

## 4. Hardware error logs

- Kernel: `journalctl -k -b -1 | grep -iE 'mce|machine check|edac|hardware error|pcie|aer|nvme|ata[0-9]|i/o error'`.
- Memory: `ras-mc-ctl --errors` if rasdaemon is installed; EDAC counters under `/sys/devices/system/edac`.
- BMC/IPMI event log where available: `ipmitool sel list | tail -30`.
- Disk health: `smartctl -a /dev/<DISK>` — reallocated sectors, pending sectors, media errors, NVMe `critical_warning`.

## 5. Thermal and power

- Current temperatures: `sensors` (lm-sensors).
- Thermal throttling in logs: `journalctl -k | grep -iE 'thermal|throttl|temperature'`.
- Power events: a sudden journal end with no thermal or hardware messages is consistent with PSU, UPS or power-cable problems; check the UPS log if you have one.
- Consumer or small-form-factor hardware under sustained load often fails thermally first; check airflow and dust before software.

## 6. Storage

- ZFS: `zpool status -v`, `zpool events | tail -30`. LVM/ext4: `dmesg -T | grep -iE 'ext4|xfs|lvm|i/o error'`.
- Full pools or thin pools stall guests: `zpool list`, `lvs`.
- Shared storage (NFS/iSCSI/Ceph): a hung mount can freeze `pvesr`, backups and the UI; check `mount | grep -E 'nfs|ceph'` and the storage server.

## 7. Guests and services after recovery

- `qm list` / `pct list` — which guests auto-started.
- `systemctl --failed` on the node.
- `pvesm status` — storages online.
- Confirm backups ran: check recent task history in the UI or `/var/log/pve/tasks`.

## 8. Continuous visibility

A freeze leaves no data unless something was recording. Consider:
- A metrics agent shipping to another host, so history survives the node.
- A hardware watchdog (`softdog` or the platform's) so a hang becomes a reboot with a log trail.
- Remote syslog/journal forwarding to a second machine.

## 9. Output

State: what happened (freeze, reboot, quorum loss), the evidence, the most likely cause, and what monitoring would confirm it next time. If the cause is not provable, say so and list the unresolved hypotheses.
