---
name: node-health-triage
description: Use when cluster nodes show anomalies, hardware alerts fire, GPU ECC/Xid errors appear, or node readiness changes.
---

# Node Health Triage

## Overview

Triages node health issues in GPU clusters. Analyzes hardware alerts, driver errors, and system logs to determine whether a node should be isolated, recovered, or replaced. Includes blast radius assessment to understand impact on running workloads and multi-node training jobs.

This skill covers the full lifecycle from initial alert through fault attribution, impact analysis, and actionable remediation steps with specific commands and estimated downtime.

## When to Use

- GPU hardware alerts: ECC errors (correctable or uncorrectable), Xid errors, thermal throttling
- Node status changes: `NotReady`, `SchedulingDisabled`, or repeated restarts of kubelet/device-plugin
- Driver crashes or kernel panics on GPU nodes
- Network interface errors on GPU nodes: InfiniBand link flaps, NIC firmware errors, RDMA failures
- Periodic node fleet health audits or pre-job validation checks
- IPMI/BMC alerts: power supply degradation, fan failures, ambient temperature warnings

**Do NOT use for:**
- Scheduling policy issues (use `scheduler-diagnoser`)
- Software-level job failures such as OOM, CUDA version mismatches, or user code bugs (use `training-job-debugger`)
- Networking issues unrelated to node hardware (escalate to the network team or a dedicated network runbook)
- Storage subsystem issues unless they are local NVMe on the affected node

## Inputs

Gather these before starting triage. Not all are required — work with what is available, but flag gaps.

### 1. Node Status
```bash
# Kubernetes
kubectl describe node <node-name>
kubectl get node <node-name> -o yaml

# Slurm
scontrol show node <node-name>
sinfo -N -n <node-name> -l
```
Key fields: conditions, taints, allocatable vs capacity, kernel version, kubelet version.

### 2. GPU Health
```bash
# Basic GPU status
nvidia-smi
nvidia-smi -q  # detailed query

# ECC error counts
nvidia-smi --query-gpu=ecc.errors.corrected.volatile.total,ecc.errors.corrected.aggregate.total,ecc.errors.uncorrected.volatile.total,ecc.errors.uncorrected.aggregate.total --format=csv

# NVLink status
nvidia-smi nvlink -s
nvidia-smi nvlink -e  # error counters

# Xid errors from kernel log
dmesg | grep -i "xid"
journalctl -k | grep -i "xid"
```

### 3. System Logs
```bash
dmesg --time-format=iso | tail -500
journalctl -k --since "1 hour ago"
journalctl -u nvidia-fabricmanager --since "1 hour ago"
cat /var/log/messages | tail -500
```

### 4. Hardware Alerts
```bash
# IPMI sensor readings
ipmitool sensor list
ipmitool sel list  # system event log

# Temperature
nvidia-smi --query-gpu=temperature.gpu,temperature.memory --format=csv
```

### 5. Network Status
```bash
# InfiniBand
ibstat
ibstatus
perfquery  # port counters
ibdiagnet   # full fabric diagnostics

# General NIC
ethtool <interface>
ip -s link show <interface>
```

### 6. Job Impact
```bash
# Kubernetes — pods on node
kubectl get pods --all-namespaces --field-selector spec.nodeName=<node-name>

# Slurm — jobs on node
squeue -w <node-name>

# Check checkpoint recency for affected jobs
# (job-specific — look for latest checkpoint timestamp in job output or shared storage)
```

## The Process (Phased Workflow)

### Phase 1 — Severity Classification

Classify the issue into one of three severity levels based on the evidence collected.

#### Red — Isolate Immediately

The node is actively producing incorrect results or is at imminent risk of failure. Action required within minutes.

Triggers:
- Uncorrectable ECC error (DRAM/HBM DBE) — any count
- Xid 79: GPU has fallen off the bus
- Xid 119: GSP error (firmware/hardware failure)
- Xid 48: Double bit ECC error
- Xid 31: GPU memory page fault (if persistent, not one-off)
- Xid 74: NVLink error with link degradation
- Kernel panic or machine check exception (MCE)
- NVLink failure (links down in `nvidia-smi nvlink -s`)
- Fabric Manager crash on NVSwitch systems
- GPU not visible to `nvidia-smi` (device missing)
- PCIe uncorrectable errors in `dmesg`

Action: Proceed immediately to Phase 3 (blast radius) and Phase 4 (isolate). Do not wait.

#### Yellow — Monitor, Schedule Drain

The node is functioning but showing degradation patterns. Action within hours.

Triggers:
- Correctable ECC errors trending upward (rate > 1 per hour sustained, or aggregate count growing across reboots)
- Thermal throttling events (GPU temp sustained above 80°C or memory temp approaching limits)
- Intermittent Xid errors (Xid 43, 45) that self-recover
- Xid 68: Correctable parity error (track frequency)
- InfiniBand link flaps (link going down/up repeatedly)
- Single correctable PCIe errors
- Fan running at 100% RPM without thermal cause
- Power supply redundancy lost (one PSU failed, running on backup)

Action: Continue to Phase 2 for root cause, then plan a maintenance window.

#### Green — Informational

One-off events that do not indicate ongoing issues. Log and continue monitoring.

Triggers:
- Single correctable ECC error with no recurrence
- Brief thermal spike that resolved (e.g., during job startup burst)
- Xid 13: Graphics engine exception (usually software bug, not hardware)
- One-off Xid 45 (preemptive cleanup, driver recovered)
- IPMI events that cleared themselves

Action: Document in fleet tracking. No node action needed. Monitor for recurrence.

### Phase 2 — Fault Attribution

Determine the failing component. This drives the repair/replace decision.

| Symptom | Likely Component | Confirming Evidence |
|---|---|---|
| Xid 48, 63, 64 (ECC uncorrectable) | GPU memory (HBM) | `nvidia-smi -q` shows uncorrectable counts; specific GPU index |
| Xid 61, 62, 68 (ECC correctable) | GPU memory (HBM) — early degradation | Increasing aggregate counts across reboots |
| Xid 79 (fallen off bus) | PCIe link or GPU die | Check `dmesg` for PCIe errors; if PCIe errors precede Xid, suspect riser/motherboard |
| Xid 74 (NVLink error) | NVLink on GPU or NVSwitch baseboard | `nvidia-smi nvlink -e` shows errors on specific links; if multiple GPUs same baseboard, suspect NVSwitch |
| Xid 119 (GSP error) | GPU firmware/die | Persists after driver reinstall; RMA candidate |
| Xid 43 (GPU stopped responding) | GPU die, driver, or thermal | Check temps first; if cool, check driver version; if driver is fine, suspect die |
| Xid 31 (page fault) | Usually software; hardware if persistent | Reproduced across different workloads = hardware |
| Thermal throttling | Cooling system | Check fan RPM, ambient temp, thermal paste age, airflow obstruction |
| InfiniBand link flaps | Cable or transceiver | `ibdiagnet` cable tests; swap cable to confirm; check both ends |
| PCIe errors without GPU Xid | Motherboard, riser card, or PSU | Check slot, reseat card, test different slot if possible |
| Fabric Manager crash | NVSwitch or baseboard | Affects all GPUs on baseboard; check NVSwitch error logs |
| Kernel MCE | CPU, memory (system RAM), or chipset | `mcelog` output; address decoding shows DIMM location |

**Key disambiguation rules:**
- GPU errors appearing immediately after a driver update → likely driver issue, not hardware. Roll back driver to confirm.
- Same Xid on multiple GPUs simultaneously → suspect shared component (NVSwitch, PCIe switch, PSU, baseboard).
- Same Xid on same GPU across reboots → hardware fault on that specific GPU.
- Errors only under load → thermal or power delivery issue. Check power draw vs. spec.

### Phase 3 — Blast Radius Assessment

Determine the full impact of the failure.

#### Step 3a: Identify Affected GPUs
- Single GPU failure: Only workloads on that GPU are directly affected.
- NVLink failure: All GPUs in the NVLink domain may be affected (on DGX/HGX, this is typically all 8 GPUs per baseboard).
- NVSwitch/Fabric Manager failure: All GPUs on the baseboard are affected.

#### Step 3b: Identify Affected Workloads
List every job running on the node with:
- Job ID and owner
- Number of GPUs used on this node
- Whether the job is single-node or multi-node
- Time since last checkpoint

#### Step 3c: Assess Multi-Node Impact
For distributed training jobs (multi-node):
- **All ranks will fail.** If one node in an NCCL collective goes down, the entire distributed job will hang or crash after the NCCL timeout (default: ~3 minutes with `NCCL_TIMEOUT`).
- Total GPU impact = all GPUs across all nodes in that job, not just the failed node.
- Example: A 4-node × 8-GPU job loses 1 node → all 32 GPUs are effectively idle until the job is restarted.

#### Step 3d: Data at Risk
- Check last checkpoint time. Time since last checkpoint × training cost per hour = wasted compute.
- Check if any in-memory state (e.g., optimizer state, data loader position) is unrecoverable.
- Check shared storage health — if the node failure caused incomplete writes, data corruption is possible.

### Phase 4 — Action Recommendation

Based on severity, fault attribution, and blast radius, recommend one of three actions.

#### Action A: Isolate (Red Severity)

For immediate hardware failures where the node cannot be trusted.

```bash
# 1. Cordon the node (prevent new scheduling)
kubectl cordon <node-name>
# or for Slurm:
scontrol update nodename=<node-name> state=drain reason="GPU hardware failure - Xid <code>"

# 2. Notify job owners if possible (check blast radius from Phase 3)

# 3. If multi-node training jobs are affected, they will NCCL timeout.
#    Wait for the timeout (typically 3-5 minutes) or kill explicitly:
kubectl delete pod <pod-name> --grace-period=60
# or for Slurm:
scancel <job-id>

# 4. Evict remaining pods
kubectl drain <node-name> --ignore-daemonsets --delete-emptydir-data --timeout=300s

# 5. Mark for repair
kubectl label node <node-name> node-health=failed --overwrite
# Log to fleet tracker with timestamp, error codes, and action taken
```

#### Action B: Drain and Repair (Yellow Severity)

For degrading nodes that can tolerate a scheduled maintenance window.

```bash
# 1. Cordon to prevent new work
kubectl cordon <node-name>

# 2. Wait for running jobs to complete or reach a checkpoint
#    Monitor job progress; do NOT evict mid-training if avoidable

# 3. Once drained, attempt repair:
#    - GPU reset: nvidia-smi -r -i <gpu-index>
#    - Driver reinstall: reinstall nvidia driver + CUDA toolkit
#    - Firmware update: check if GPU/NIC firmware is outdated
#    - Cable reseat: for InfiniBand link issues
#    - Reboot: if kernel-level issues

# 4. Validate after repair
nvidia-smi -q                          # GPU visible and healthy
nvidia-smi --query-gpu=ecc.errors.uncorrected.volatile.total --format=csv  # zero errors
dcgmi diag -r 3                        # DCGM diagnostic level 3 (stress test)
# Run NCCL allreduce test across GPUs
nccl-tests/build/all_reduce_perf -b 8 -e 128M -f 2 -g 8

# 5. Uncordon if healthy
kubectl uncordon <node-name>
```

#### Action C: Replace (Red + Hardware Confirmed)

When repair is not possible or the component is faulty at the die/HBM level.

```bash
# 1. Isolate (same as Action A steps 1-4)
# 2. Open RMA ticket with:
#    - Node serial number, GPU serial number (nvidia-smi -q | grep Serial)
#    - Error codes and timestamps
#    - dmesg and nvidia-bug-report.sh output
# 3. If spare node available, add to cluster and rebalance
# 4. Update fleet inventory
```

**Downtime Estimates:**
| Action | Estimated Downtime |
|---|---|
| GPU reset (`nvidia-smi -r`) | 1-5 minutes |
| Driver reinstall + reboot | 15-30 minutes |
| Cable reseat (InfiniBand) | 10-20 minutes |
| Firmware update + reboot | 20-45 minutes |
| GPU RMA/replacement | 1-14 days depending on spares inventory |
| Full node replacement | 1-14 days |

## Output Format

Produce a structured triage report with the following sections:

```
## Node Health Triage Report

**Node:** <node-name>
**Timestamp:** <ISO 8601>
**Triaged by:** AI agent / <operator>

### Severity: RED / YELLOW / GREEN

### Fault Summary
- **Component:** <GPU memory / NVLink / PCIe / NIC / cooling / PSU / driver / OS>
- **Evidence:** <specific error codes, log lines, sensor readings>
- **Isolated vs Systemic:** <this node only / affects N nodes in fleet>

### Affected Workloads

| Job ID | Owner | GPUs on Node | Total Job GPUs | Last Checkpoint | Impact |
|--------|-------|-------------|----------------|-----------------|--------|
| ...    | ...   | ...         | ...            | ...             | ...    |

### Action Plan
1. <step with specific command>
2. <step with specific command>
...

### Estimated Downtime
<duration and explanation>

### Follow-Up Monitoring
- <what to watch>
- <for how long>
- <escalation criteria>
```

## Examples

### Example: Xid 79 on Node in 32-GPU Distributed Training Job

**Scenario:** Node `gpu-node-17` is part of a 4-node × 8-GPU distributed training job (job ID `train-llm-405`). The job is training a large language model using FSDP across 32 GPUs. An Xid 79 error appears in dmesg on `gpu-node-17` for GPU 3.

**Input evidence:**
```
# dmesg on gpu-node-17
[483291.234] NVRM: Xid (PCI:0000:3b:00): 79, pid=44021, GPU has fallen off the bus.
[483291.235] NVRM: GPU 0000:3b:00.0: GPU has fallen off the bus.
[483291.512] pcieport 0000:00:03.0: AER: Uncorrected (Fatal) error received
[483292.100] nvidia-gpu 0000:3b:00.0: GPU is lost, unable to communicate

# nvidia-smi
Unable to determine the device handle for GPU 0000:3B:00.0: GPU is lost.
GPU 0-2,4-7: Normal operation
GPU 3: ERR! (fallen off bus)
```

**Triage execution:**

#### Phase 1 — Severity: RED

Xid 79 (GPU fallen off the bus) is an immediate Red severity event. The GPU is no longer communicating over PCIe. This is not recoverable without at minimum a reboot, and likely indicates hardware failure.

#### Phase 2 — Fault Attribution

- **Primary component:** GPU 3 PCIe link or GPU die
- **Evidence:** Xid 79 accompanied by PCIe AER Uncorrected Fatal error on port `0000:00:03.0`. The PCIe fatal error preceding the Xid suggests the root cause is at the PCIe level — possibly the GPU die, the PCIe riser, or the motherboard PCIe slot.
- **Disambiguation:** This is the first occurrence on this node. No recent driver update. Other GPUs on the same baseboard are healthy, ruling out NVSwitch or shared power issue. The PCIe AER error points to GPU 3's specific PCIe link.

#### Phase 3 — Blast Radius

- **Direct impact:** GPU 3 on `gpu-node-17` is dead.
- **NVLink domain:** On DGX/HGX systems, all 8 GPUs share NVLink fabric. GPU 3 being off-bus may cause NVLink errors on other GPUs. However, since the other 7 GPUs show normal status, NVLink is currently functional among them.
- **Multi-node impact:** Job `train-llm-405` uses NCCL for all-reduce across 32 GPUs (4 nodes × 8 GPUs). With GPU 3 gone, the NCCL rank on that GPU will stop responding. NCCL will hit its timeout (default ~180s) and all 32 ranks will abort. **All 4 nodes' GPUs (32 total) are effectively idle until the job restarts.**
- **Data at risk:** Last checkpoint was 12 minutes ago. At the job's compute cost, this represents ~12 minutes of wasted training compute across 32 GPUs.

#### Phase 4 — Action Plan

**Recommendation: Isolate `gpu-node-17`, restart job on 3 healthy nodes + 1 replacement.**

```bash
# Step 1: Cordon the node immediately
kubectl cordon gpu-node-17

# Step 2: The distributed job will NCCL timeout in ~3 minutes.
# Wait for the timeout, or kill the job explicitly to free the other 3 nodes faster:
kubectl delete pod train-llm-405-worker-0 --grace-period=30  # node-17's pod

# Step 3: Once NCCL timeout hits, all pods will exit.
# Verify the other 3 nodes are healthy:
for node in gpu-node-14 gpu-node-15 gpu-node-16; do
  echo "=== $node ==="
  ssh $node nvidia-smi --query-gpu=ecc.errors.uncorrected.volatile.total --format=csv
done

# Step 4: Drain gpu-node-17 fully
kubectl drain gpu-node-17 --ignore-daemonsets --delete-emptydir-data --timeout=120s

# Step 5: Label for repair
kubectl label node gpu-node-17 node-health=failed --overwrite

# Step 6: Assign a replacement node (gpu-node-22 from spare pool)
kubectl uncordon gpu-node-22
kubectl label node gpu-node-22 node-pool=training --overwrite

# Step 7: Restart the training job from last checkpoint
# Update job manifest to use gpu-node-22 instead of gpu-node-17 (or let scheduler pick)
# Ensure CHECKPOINT_PATH points to the latest checkpoint (12 min ago)
kubectl apply -f train-llm-405-job.yaml

# Step 8: Open RMA investigation for gpu-node-17
# Collect diagnostics first:
ssh gpu-node-17 nvidia-bug-report.sh
ssh gpu-node-17 "dmesg > /tmp/dmesg-$(date +%Y%m%d).log"
# Attempt GPU reset after diagnostics:
ssh gpu-node-17 nvidia-smi -r -i 3  # will likely fail for Xid 79
# If reset fails, reboot and run DCGM diagnostics:
ssh gpu-node-17 reboot
# After reboot:
ssh gpu-node-17 dcgmi diag -r 3
```

**Estimated downtime:**
- Job `train-llm-405`: ~10-15 minutes (NCCL timeout + pod rescheduling + checkpoint reload)
- Node `gpu-node-17`: Unknown — depends on whether GPU recovers after reboot or needs RMA (hours to days)

**Follow-up monitoring:**
- After reboot of `gpu-node-17`, run `dcgmi diag -r 3`. If GPU 3 passes, put node back in service with increased monitoring (check ECC counts hourly for 48 hours).
- If GPU 3 fails diagnostics or Xid 79 recurs, proceed with RMA.
- Monitor the other 3 nodes in the training job for any sympathetic errors (sometimes a bad GPU can cause transient issues on peers during the failure event).
- Check fleet-wide for any other Xid 79 occurrences — if multiple nodes hit this simultaneously, investigate shared infrastructure (power, cooling, firmware version).

## Key Principles

1. **Safety first** — when in doubt, isolate the node. A false positive (unnecessary isolation) costs one node of downtime. A false negative (leaving a bad node in service) can corrupt training runs, waste GPU-hours, or cause cascading failures.

2. **ECC errors are leading indicators** — correctable ECC errors today become uncorrectable errors tomorrow. Track rates, not just counts. A node with accelerating correctable ECC should be scheduled for proactive replacement.

3. **Isolated vs systemic** — always check whether the issue is confined to one node or affecting multiple nodes. Fleet-wide errors after a driver update = driver bug. Fleet-wide errors with no config change = environmental (power, cooling) or firmware issue.

4. **Recent changes matter** — GPU errors appearing right after a driver update, firmware flash, or kernel upgrade are likely caused by that change. Roll back before concluding hardware fault.

5. **Document everything** — every triage event should be logged with node ID, timestamps, error codes, action taken, and outcome. This data drives fleet reliability metrics, RMA trends, and vendor discussions.

6. **Verify after repair** — never return a node to service without running validation (DCGM level 3 diagnostics, NCCL allreduce tests, ECC recheck). A node that "looks fine" in `nvidia-smi` may still fail under load.

7. **Minimize blast radius** — when draining a node, consider checkpoint timing. Evicting a training job 5 minutes before its next checkpoint wastes all compute since the last checkpoint. If Yellow severity, wait for the checkpoint.

## Domain Knowledge

### NVIDIA Xid Error Code Reference

| Xid | Description | Severity | Typical Action |
|-----|-------------|----------|----------------|
| 13 | Graphics engine exception | Green | Usually software bug; check CUDA code |
| 31 | GPU memory page fault | Yellow/Red | Software if one-off; hardware if persistent across workloads |
| 43 | GPU stopped responding | Yellow | Check thermals first, then driver, then hardware |
| 45 | Preemptive cleanup | Green/Yellow | Driver recovered; monitor for recurrence |
| 48 | Double bit ECC error (DBE) | Red | Uncorrectable memory error; isolate immediately |
| 61 | ECC: contained (correctable, SRAM) | Yellow | Track rate; schedule replacement if accelerating |
| 62 | ECC: uncontained (uncorrectable, SRAM) | Red | Isolate; data integrity at risk |
| 63 | ECC: row remapped (correctable) | Yellow | GPU is self-healing but row budget is finite; monitor |
| 64 | ECC: row remap failure | Red | GPU exhausted row remap budget; replace |
| 68 | Correctable parity error | Yellow | Track frequency; > 1/hour sustained = schedule drain |
| 69 | Uncorrectable parity error | Red | Isolate immediately |
| 74 | NVLink error | Red | Check all NVLinks; may cascade; check NVSwitch |
| 79 | GPU has fallen off the bus | Red | PCIe failure; GPU may be dead; reboot required |
| 119 | GSP error | Red | GPU firmware/hardware failure; RMA candidate |

### ECC Error Interpretation

- **SRAM correctable:** Common in normal operation. Track rate. Concern threshold: > 1 error per hour sustained over 24 hours. NVIDIA GPUs have SRAM ECC that transparently corrects these.
- **DRAM/HBM uncorrectable:** Critical. Any single occurrence means data corruption is possible. Isolate immediately.
- **Volatile vs aggregate counts:** Volatile resets on driver reload/reboot. Aggregate persists across reboots (stored in GPU infoROM). Rising aggregate count across reboots = degrading hardware.
- **Row remapping:** Modern GPUs (A100, H100) can remap failed memory rows. Check `nvidia-smi -q` for remapped rows. When remap budget exhausts (max ~40 rows), GPU reports Xid 64 and must be replaced.

### Thermal Thresholds

| GPU | Shutdown Temp | Throttle Temp | Target Operating |
|-----|--------------|---------------|------------------|
| A100 SXM | 92°C | 83°C | < 75°C |
| A100 PCIe | 92°C | 83°C | < 75°C |
| H100 SXM | 95°C | 83°C | < 75°C |
| H100 PCIe | 95°C | 83°C | < 75°C |
| H200 | 95°C | 83°C | < 75°C |

Memory (HBM) temperature is tracked separately and can throttle before GPU die temp.
Check with: `nvidia-smi --query-gpu=temperature.gpu,temperature.memory --format=csv`

### NVLink and NVSwitch

- NVLink connects GPUs within a node. On DGX A100: 12 NVLink connections per GPU, 600 GB/s bidirectional per GPU. On DGX H100: 18 NVLinks per GPU via NVSwitch, 900 GB/s per GPU.
- NVSwitch is the central switch connecting all GPUs. A failure in NVSwitch can take down all GPU-to-GPU communication on the baseboard.
- Fabric Manager is the userspace service managing NVSwitch. If it crashes, all GPUs lose NVLink connectivity. Restart Fabric Manager first before suspecting hardware.
- Degraded NVLink (some links down, not all) reduces bandwidth but may not break functionality. Check with `nvidia-smi nvlink -s` for link states.

### InfiniBand Diagnostics

- `ibstat` — shows port state and link speed. Both ports should show `Active` and the expected rate (e.g., HDR 200 Gb/s, NDR 400 Gb/s).
- `ibstatus` — quick overview of all IB devices.
- `perfquery` — port counters including error counters. Key fields: `SymbolErrorCounter`, `LinkErrorRecoveryCounter`, `LinkDownedCounter`, `PortRcvErrors`, `PortXmitDiscards`.
- Link flaps (`LinkDownedCounter` incrementing) — most often cable or transceiver issue. Swap cable. Check both switch port and HCA port.
- `ibdiagnet` — comprehensive fabric diagnostic. Run from a management node.

### GPU Reset and Recovery

```bash
# Attempt GPU reset (works for some Xid errors without reboot)
nvidia-smi -r -i <gpu-index>

# If reset fails, try resetting via PCIe (requires root)
echo 1 > /sys/bus/pci/devices/<pci-address>/reset

# Full driver reload (affects ALL GPUs on the node)
# WARNING: kills all GPU workloads on the node
rmmod nvidia_uvm nvidia_drm nvidia_modeset nvidia
modprobe nvidia

# Last resort: reboot
reboot
```

GPU reset (`nvidia-smi -r`) can recover from: Xid 43 (sometimes), Xid 45, some Xid 31.
GPU reset will NOT recover from: Xid 79, Xid 48, Xid 119, Xid 64.

### DCGM Diagnostics

```bash
# Level 1: Quick check (~15 seconds)
dcgmi diag -r 1

# Level 2: Medium check (~2 minutes) — includes memory bandwidth test
dcgmi diag -r 2

# Level 3: Full stress test (~10-15 minutes) — includes SM stress, memory stress, PCIe bandwidth
dcgmi diag -r 3

# Run on specific GPU
dcgmi diag -r 3 -i <gpu-index>
```

Always run level 3 diagnostics before returning a repaired node to production. A node that passes level 1 may still fail under the sustained load of level 3.

## Related Skills

- Use `scheduler-diagnoser` when the symptom is unschedulable jobs and node hardware evidence is absent.
- Use `training-job-debugger` when a job fails on healthy nodes or the first error is in user code, data loading, CUDA, or NCCL.
- Use `serving-incident-triage` when node health affects a customer-facing inference endpoint.
- Use `gpu-capacity-planner` when repeated node failures create a sustained fleet capacity gap.
- Use `ai-infra-oncall-copilot` when node alerts are part of a broader incident and severity or communication is unclear.

## Common Mistakes

- Leaving a node schedulable while investigating Red-severity GPU, PCIe, or NVLink evidence.
- Treating all Xid codes equally instead of classifying data-integrity and recoverability risk.
- Restarting or draining without checking affected jobs, checkpoint recency, and multi-node blast radius.
- Returning a node to production based only on `nvidia-smi` visibility.
- Ignoring fleet-wide correlation after driver, firmware, kernel, power, or cooling changes.
- Reporting hardware attribution without evidence, confidence, and validation steps.

## Quality Checklist

- [ ] Severity is classified as Red, Yellow, or Green with supporting evidence.
- [ ] Fault attribution names the suspected component and competing hypotheses.
- [ ] Blast radius includes affected workloads, multi-node impact, and checkpoint/data risk.
- [ ] Action plan states isolate, drain/repair, replace, or monitor with exact commands.
- [ ] Confidence and data gaps are explicit before any destructive action.
- [ ] Node return-to-service requires DCGM or equivalent stress validation, not just process restart.
