---
name: training-job-debugger
description: Use when a training job fails, exits abnormally, hangs, repeatedly restarts, or produces NaN/Inf during training.
---

# Training Job Debugger

## Overview

The most frequently used skill for AI training platform teams. Debugs training job failures by systematically analyzing logs, exit codes, and runtime behavior to classify the problem and provide a prioritized investigation path.

Training jobs fail in complex ways — a single GPU running out of memory can manifest as NCCL timeouts on 31 other GPUs, a corrupted data sample can trigger a CUDA device-side assert that looks like a hardware error, and a misconfigured environment variable can cause silent numerical divergence. This skill cuts through the noise by working backwards from symptoms to root cause, always prioritizing the *first* error across *all* ranks and workers.

## When to Use

**Use this skill when:**
- Training job exits with a non-zero exit code
- Job hangs with no progress in the step counter
- Repeated OOM kills across job attempts
- NCCL or other communication library timeouts in distributed jobs
- Data loading errors during training (broken pipe, corrupted records, worker crashes)
- Job succeeds but produces NaN/Inf in losses or gradients
- Job repeatedly restarts without making progress (crash loop)
- Job exits with cryptic CUDA errors

**Do NOT use this skill for:**
- Performance optimization (throughput, MFU) — use `distributed-training-profiler`
- Capacity planning and scheduling — use `gpu-capacity-planner`
- Deep OOM analysis requiring memory profiling — start here, escalate to `oom-rootcause-analyzer`
- Network topology or fabric issues — use `node-health-triage` when node hardware is implicated; otherwise escalate to the network team

## Inputs

Gather as many of these as possible before starting. More context = faster diagnosis.

### 1. Training Logs
- stdout/stderr from **all** ranks/workers, not just rank 0
- Launcher/orchestrator logs (torchrun, deepspeed launcher, Slurm job log)
- Timestamps are critical — ensure logs have them

### 2. Exit Code and Termination Signal
- Process exit code (check `$?` or job status)
- Termination signal if killed externally (SIGKILL, SIGTERM, etc.)
- Whether the job was preempted or evicted by the scheduler

### 3. Job Specification
- YAML/config defining: resources requested (GPU count/type, memory, CPU, shared memory)
- Container image and tag
- Command and arguments
- Environment variables (especially NCCL_*, CUDA_*, PYTORCH_* prefixed)
- Volumes and mounts

### 4. Resource Utilization
- GPU memory usage over time (nvidia-smi, DCGM, or monitoring system)
- CPU and system memory usage
- Disk I/O and available space on scratch/data/checkpoint volumes
- Network utilization (especially for multi-node)

### 5. Cluster Events
- Pod events (Kubernetes) or job events (Slurm) around time of failure
- Node-level events: hardware errors, NVLink/InfiniBand link flaps, Xid errors in dmesg
- Scheduler actions: preemptions, evictions, node drain

### 6. Recent Changes (Optional but Valuable)
- Code changes since last successful run
- Container image updates
- Configuration changes (batch size, model size, optimizer, data path)
- Infrastructure changes (driver updates, cluster maintenance)

## The Process (Phased Workflow)

### Phase 1 — Failure Classification

Parse the exit code and top-level log output to classify the failure into one of these categories:

| Category | Typical Signals |
|---|---|
| **OOM (GPU)** | Exit 137, `CUDA out of memory`, `RuntimeError: CUDA error: out of memory` |
| **OOM (CPU/System)** | Exit 137, `oom-kill` in dmesg/pod events, `Cannot allocate memory` |
| **NCCL / Communication** | `NCCL timeout`, `NCCL error`, `Socket Timeout`, `Connection refused/reset` |
| **Data Loading** | `BrokenPipeError`, `DataLoader worker exited unexpectedly`, file not found, corruption |
| **CUDA Error** | `device-side assert`, `illegal memory access`, `CUBLAS_STATUS_*` |
| **Python Exception** | Standard traceback — `ValueError`, `KeyError`, `RuntimeError` (non-CUDA) |
| **Infrastructure** | Node failure, preemption, image pull failure, mount failure, disk full |
| **Configuration** | Shape mismatch, missing keys in checkpoint, wrong world size, env var issues |
| **NaN/Inf Divergence** | `Loss is NaN`, `Inf` in gradient norms, training continues but metrics are garbage |

**Action:** Assign a primary classification. If ambiguous, note the top 2-3 candidates and proceed — Phase 2 will disambiguate.

### Phase 2 — Log Analysis

This is the most critical phase. Approach it systematically:

**Step 2a — Find the First Error Across All Ranks**

```
DO NOT just look at rank 0 logs.
In distributed training, rank 0 errors are often SECONDARY.

Procedure:
1. Collect error/exception lines from ALL ranks
2. Sort by timestamp
3. The earliest error is your primary suspect
4. If timestamps are unavailable, look for the rank whose error is NOT
   "NCCL timeout" or "Connection reset" — those are usually secondary
```

**Step 2b — Build a Timeline**

Construct a timeline working backwards from the failure:

```
[T-N]   Last successful training step logged (step number, timestamp)
[T-2]   Last warning or anomaly before failure
[T-1]   First error on any rank
[T-0]   Failure / exit on primary failing rank
[T+1]   Cascading errors on other ranks
[T+2]   Job marked as failed by orchestrator
```

**Step 2c — Check for Preceding Warnings**

Look for these warning patterns that often precede failures:
- Increasing step time (gradual memory leak or thermal throttling)
- `UserWarning` about tensor sizes, deprecated APIs
- Retries on data loading or communication
- GPU ECC errors or NVLink errors in system logs
- Checkpoint save taking progressively longer (disk filling up)

**Step 2d — Examine Stack Traces**

For Python exceptions:
- Read the full traceback, not just the last line
- Identify whether the error is in user code, framework code, or CUDA runtime
- Check if the same error appears across multiple ranks or just one

### Phase 3 — Environment Verification

Before diving deeper into the root cause, rule out environment issues. These are the most common and most easily missed.

**Step 3a — Container / Image**

```
Verify:
- Image tag matches expected version
- Base image CUDA version matches cluster driver capability
- Required libraries are present and correct versions
- No conflicting packages (multiple PyTorch versions, etc.)
```

**Step 3b — Environment Variables**

Check these critical environment variables:

```
# NCCL configuration
NCCL_DEBUG              # Set to INFO for debugging, WARN for production
NCCL_TIMEOUT            # Default 1800s (30 min). Jobs hanging less than this aren't NCCL.
NCCL_IB_DISABLE         # Set to 1 to bypass InfiniBand (useful for isolation)
NCCL_SOCKET_IFNAME      # Must match actual network interface name
NCCL_P2P_DISABLE        # Sometimes needed for certain GPU topologies

# CUDA configuration
CUDA_VISIBLE_DEVICES    # Must be set correctly per rank, or left unset for auto
CUDA_LAUNCH_BLOCKING    # Set to 1 for synchronous CUDA debugging

# PyTorch
MASTER_ADDR             # Must be resolvable from all nodes
MASTER_PORT             # Must be open and not conflicting
WORLD_SIZE              # Must match actual number of processes
RANK / LOCAL_RANK       # Must be unique and correctly assigned

# System
LD_LIBRARY_PATH         # Conflicts here cause mysterious crashes
PYTHONPATH              # Wrong path = wrong code version running
SHM_SIZE / /dev/shm     # Too small = DataLoader failures with num_workers > 0
```

**Step 3c — Resource Allocation**

```
Verify:
- GPUs actually allocated match what the job expects
- Shared memory (/dev/shm) is large enough (default 64MB is almost always too small)
- CPU count sufficient for data loading workers
- Disk space available on all relevant mounts (data, checkpoints, tmp)
```

**Step 3d — Driver and CUDA Compatibility**

```
Check:
- nvidia-smi reports healthy GPUs on the node
- CUDA toolkit version in container <= driver-supported CUDA version
- No Xid errors in dmesg on the nodes used
- NVLink/NVSwitch status for multi-GPU nodes
```

### Phase 4 — Root Cause Determination

Correlate findings from Phases 1-3 to determine root cause.

**Step 4a — Correlate Evidence**

Map each finding to the failure classification from Phase 1:
- Does the evidence support the initial classification?
- If not, reclassify based on the evidence

**Step 4b — Distinguish Primary vs Secondary Failures**

```
Common cascading patterns:
- One rank OOM → NCCL timeout on all other ranks
- One rank data error → collective hang → timeout on all ranks
- Network partition → subset of ranks lose contact → NCCL errors
- Disk full → checkpoint write fails → next step crashes on corrupted state
- Node kernel panic → all pods on node die → remaining ranks timeout
```

**Step 4c — Determine if Deterministic or Flaky**

| Signal | Likely Deterministic | Likely Flaky |
|---|---|---|
| Same error every run | Yes | |
| Fails at same step | Yes | |
| Fails at random steps | | Yes |
| Only fails at scale | | Yes (often infra) |
| Fails after config change | Yes | |
| Worked yesterday, fails today | | Yes (often infra/env) |

**Step 4d — State the Root Cause**

Format:
```
Root Cause: [concise statement]
Evidence: [list of supporting findings]
Confidence: HIGH / MEDIUM / LOW
Alternative hypotheses: [if confidence < HIGH]
```

### Phase 5 — Fix Recommendations

For each identified cause, provide specific, actionable fixes.

**Step 5a — Generate Fixes**

Each fix must include:
1. What to change (specific command, config change, code change)
2. Why it fixes the problem
3. How to verify it worked
4. Risk/impact of the change

**Step 5b — Rank by Likelihood**

Order recommendations by:
1. Confidence that this is the actual cause
2. Ease of implementation
3. Risk of the fix itself

**Step 5c — Preventive Measures**

After the immediate fix, suggest:
- Monitoring or alerting that would catch this earlier
- Configuration guards or validation
- Retry/resilience improvements

## Output Format

Structure your response as follows:

```
## Training Job Failure Report

### Summary
- **Job ID:** [id]
- **Exit Code:** [code] ([signal interpretation])
- **Classification:** [category from Phase 1]
- **Duration:** ran for [X] before failure
- **Scale:** [N nodes × M GPUs]

### Timeline
| Time | Event | Rank | Severity |
|------|-------|------|----------|
| ... | Last successful step (step N) | all | info |
| ... | [warning/anomaly] | [rank] | warning |
| ... | [first error] | [rank] | error |
| ... | [cascading failures] | [ranks] | error |
| ... | Job terminated | all | fatal |

### Root Cause
**Primary:** [statement]
**Evidence:**
1. [finding 1]
2. [finding 2]
3. [finding 3]
**Confidence:** [HIGH/MEDIUM/LOW]

### Fix Recommendations
| Priority | Fix | Verification | Risk |
|----------|-----|--------------|------|
| 1 (do first) | [specific action] | [how to verify] | [low/med/high] |
| 2 | [specific action] | [how to verify] | [low/med/high] |
| 3 | [specific action] | [how to verify] | [low/med/high] |

### Prevention
- [preventive measure 1]
- [preventive measure 2]
```

## Examples

### Example: Multi-Node NCCL Timeout Caused by Single-Rank OOM

**Scenario:** A 4-node × 8-GPU (32 total GPUs) training job running LLaMA fine-tuning fails after 2 hours with NCCL timeout errors on 31 ranks.

**Input Logs (abbreviated):**

Rank 0 (Node 0, GPU 0):
```
[2024-01-15 14:00:00] Step 1450 | Loss: 2.31 | LR: 1e-4 | Time: 3.2s/step
[2024-01-15 14:00:03] Step 1451 | Loss: 2.29 | LR: 1e-4 | Time: 3.1s/step
[2024-01-15 14:30:05] [E] Watchdog caught collective operation timeout:
  WorkNCCL(SeqNum=14522, OpType=ALLREDUCE, ...) ran for 1800032 milliseconds
  before timing out.
[2024-01-15 14:30:05] RuntimeError: NCCL communicator was aborted on rank 0.
```

Ranks 1-4, 6-31 (all show similar):
```
[2024-01-15 14:30:05] [E] Watchdog caught collective operation timeout ...
[2024-01-15 14:30:05] RuntimeError: NCCL communicator was aborted on rank N.
```

Rank 5 (Node 0, GPU 5) — **THE KEY LOG**:
```
[2024-01-15 14:00:00] Step 1450 | Loss: 2.31 | LR: 1e-4 | Time: 3.2s/step
[2024-01-15 14:00:03] Step 1451 | Loss: 2.29 | LR: 1e-4 | Time: 3.1s/step
[2024-01-15 14:00:06] RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB
  (GPU 5; 79.15 GiB total capacity; 77.42 GiB already allocated; 1.12 GiB free;
  78.50 GiB reserved in total by PyTorch)
[2024-01-15 14:00:06] Process exited with code 1
```

**Analysis walkthrough:**

**Phase 1 — Classification:** Initial appearance is NCCL timeout (31 of 32 ranks report it). But we must check all ranks.

**Phase 2 — Log Analysis:**
- Sorting errors by timestamp: Rank 5 error at `14:00:06` — a full **30 minutes** before the NCCL timeouts at `14:30:05`.
- The 30-minute gap exactly matches the default `NCCL_TIMEOUT` of 1800 seconds.
- Rank 5 has a CUDA OOM, not an NCCL error.
- All other ranks were waiting for rank 5 in an allreduce collective. When rank 5 died, the collective could never complete, so all other ranks waited until the NCCL timeout.

**Phase 3 — Environment:** GPU memory shows 77.42 GiB of 79.15 GiB allocated at time of crash on rank 5. This is near-capacity. All other ranks were likely near capacity too but rank 5 tipped over first due to variable-length input sequences in this batch.

**Phase 4 — Root Cause:**
```
Root Cause: GPU OOM on rank 5 caused process exit, which made rank 5
unavailable for NCCL collectives, triggering NCCL timeout on all 31
remaining ranks after 30 minutes.

Evidence:
1. Rank 5 logged CUDA OOM 30 minutes before all other errors
2. All other errors are NCCL timeout at exactly NCCL_TIMEOUT duration later
3. GPU 5 had 77.42/79.15 GiB allocated — near capacity

Confidence: HIGH
```

**Phase 5 — Fixes:**

| Priority | Fix | Verification | Risk |
|----------|-----|--------------|------|
| 1 | Reduce per-GPU batch size from 4 to 3 (or use dynamic batching with max-tokens) | Monitor GPU memory stays below 70 GiB peak | Low — may reduce throughput ~25% |
| 2 | Enable gradient checkpointing (`model.gradient_checkpointing_enable()`) | Memory drops ~40%, step time increases ~30%, job completes | Low — well-tested technique |
| 3 | Set `NCCL_TIMEOUT=600` to fail faster (won't fix the OOM but reduces wasted GPU-hours on the timeout) | Job fails in 10 min instead of 30 min after OOM | Low |
| 4 | Add per-rank memory monitoring with alert at 90% utilization | Alert fires before OOM crash | None |

**Key insight:** The fix is to reduce memory usage, NOT to debug NCCL. The NCCL timeouts are a symptom of rank 5 dying, not a networking problem.

## Key Principles

1. **The first error matters most.** Later errors are almost always cascading consequences. Sort all errors by timestamp across all ranks before drawing conclusions.

2. **In distributed training, the failing rank is often NOT rank 0.** Rank 0 typically reports the NCCL timeout, but another rank caused the issue. Always examine all ranks.

3. **Always check the simple things first.** Before deep-diving into NCCL internals or CUDA driver bugs, check: Is the disk full? Did the image pull fail? Are environment variables correct? Is /dev/shm large enough?

4. **"Works on my machine" means environment difference.** Diff the environments: container image version, CUDA driver, installed packages, environment variables, mounted volumes.

5. **NCCL timeouts are symptoms, not root causes.** A NCCL timeout means one or more ranks stopped participating in a collective operation. Find *why* that rank stopped. Common causes: OOM, CUDA error, data loading hang, node failure.

6. **Exit code 137 needs disambiguation.** It can mean OOM kill (kernel), resource limit (cgroup), or explicit SIGKILL (preemption). Check pod events and dmesg to distinguish.

7. **Reduce NCCL_TIMEOUT for faster feedback.** The default 30-minute timeout wastes GPU-hours. Set it to 5-10 minutes during development, 10-15 minutes in production.

8. **NaN/Inf is not always a bug.** It can be learning rate too high, gradient explosion from data issues, loss function edge cases, or mixed-precision overflow. Check the loss curve leading up to it.

## Domain Knowledge

### Exit Code Reference

| Exit Code | Signal | Meaning |
|-----------|--------|---------|
| 0 | — | Success |
| 1 | — | General error (Python exception, assertion failure) |
| 2 | — | Misuse of shell command / bad arguments |
| 134 | SIGABRT (6) | Abort — often from C++ assertion failure or `torch.distributed` error |
| 137 | SIGKILL (9) | Killed — OOM kill, cgroup limit, or external SIGKILL (preemption) |
| 139 | SIGSEGV (11) | Segmentation fault — bad memory access, usually driver or native code bug |
| 143 | SIGTERM (15) | Terminated gracefully — preemption, scaling event, or manual stop |
| -6 | SIGABRT | Same as 134 (signed representation) |
| -9 | SIGKILL | Same as 137 (signed representation) |
| -11 | SIGSEGV | Same as 139 (signed representation) |

### NCCL Reference

- **Default timeout:** 1800 seconds (30 minutes), controlled by `NCCL_TIMEOUT` or `torch.distributed.init_process_group(timeout=timedelta(...))`.
- **Debug logging:** Set `NCCL_DEBUG=INFO` for full NCCL logging. `NCCL_DEBUG=WARN` for warnings only. `NCCL_DEBUG_SUBSYS=COLL,NET` for specific subsystems.
- **InfiniBand bypass:** `NCCL_IB_DISABLE=1` falls back to TCP — useful to isolate IB fabric issues.
- **P2P disable:** `NCCL_P2P_DISABLE=1` disables direct GPU-to-GPU transfers — helps isolate NVLink issues.
- **Socket interface:** `NCCL_SOCKET_IFNAME=eth0` — must match actual interface. Wrong value = connection refused.
- **NCCL version mismatch:** All ranks must use the same NCCL version. Mismatches cause subtle hangs or protocol errors.

### CUDA Error Reference

| Error | Typical Cause |
|-------|---------------|
| `CUDA out of memory` | Batch too large, memory leak, fragmentation |
| `device-side assert triggered` | Usually a data issue (index out of bounds in embedding, invalid label). Set `CUDA_LAUNCH_BLOCKING=1` to get exact location. |
| `an illegal memory access was encountered` | Code bug (out-of-bounds tensor access), driver issue, or hardware fault |
| `CUBLAS_STATUS_ALLOC_FAILED` | GPU memory exhausted during matrix operation |
| `CUBLAS_STATUS_INTERNAL_ERROR` | Often CUDA version / cuBLAS mismatch |
| `CUDA error: unknown error` | Driver crash, GPU fallen off bus (hardware), or stale CUDA context |
| `CUDA error: device kernel image is invalid` | Code compiled for wrong GPU architecture (e.g., compiled for sm_80, running on sm_90) |

### PyTorch Distributed

- **Elastic (torchrun) vs Static:** Elastic can survive worker failures and ramp up/down. Static (`torch.distributed.launch`) treats any worker death as fatal.
- **Process group initialization:** `init_process_group` blocks until all ranks join. If one rank is slow to start, all others wait. Timeout applies here too.
- **Store-based coordination:** TCPStore (default) requires MASTER_ADDR:MASTER_PORT to be reachable from all ranks. FileStore requires a shared filesystem.
- **FSDP/DDP state:** After a NCCL error, the process group is poisoned and cannot recover — the job must restart from the last checkpoint.

### Checkpoint Issues

- **Partial writes:** If a job is killed during `torch.save()`, the checkpoint file may be corrupted. Always save to a temp file and atomically rename.
- **Disk full during save:** Checkpoint save fails silently or partially. Next load crashes with unpickling error.
- **Checkpoint size explosion:** FSDP full-state checkpoints can be much larger than the model. Use sharded checkpoints.
- **Loading mismatches:** `strict=False` in `load_state_dict` hides real errors. Prefer strict loading and explicitly handle expected mismatches.

### Data Loading

- **`num_workers` too high:** Each worker consumes CPU memory for its data buffer. With large datasets or transforms, this causes CPU OOM (exit 137).
- **`num_workers` too low:** GPUs starve waiting for data. Symptom: low GPU utilization, step time variance.
- **`pin_memory=True` on NUMA systems:** Can cause memory allocation to fail if pinned memory pool is exhausted. Try `pin_memory=False` as a diagnostic.
- **`/dev/shm` too small:** DataLoader with `num_workers > 0` uses shared memory for IPC. Default 64MB is insufficient. Set to 50% of system RAM or at least several GB.
- **Data pipeline exceptions in workers:** Often surface as `BrokenPipeError` in the main process rather than the actual error. Check worker logs or set `multiprocessing_context='spawn'` and look for worker tracebacks.

### Common Quick Fixes

| Symptom | Quick Fix |
|---------|-----------|
| `CUDA out of memory` | Reduce batch size, enable gradient checkpointing, use mixed precision |
| `NCCL timeout` (all ranks) | Find the rank that actually failed (see Example above) |
| `NCCL timeout` (specific ranks) | Check network connectivity between those nodes |
| `Broken pipe` in DataLoader | Increase `/dev/shm`, reduce `num_workers`, check for data corruption |
| `device-side assert` | Set `CUDA_LAUNCH_BLOCKING=1`, check data for invalid indices/labels |
| Exit 137, no error in logs | OOM kill — check `dmesg` or pod events for OOM evidence |
| NaN loss at step 0 | Data issue or model initialization bug — check data pipeline output |
| NaN loss after N steps | Learning rate too high, gradient explosion — reduce LR, add gradient clipping |
| Job hangs (no error) | Deadlock in collective ops — check if all ranks reached the same point |
| `Permission denied` on data | Volume mount permissions, security context, or NFS export settings |

## Related Skills

- Use `oom-rootcause-analyzer` when the first error is GPU/CPU OOM and a memory budget or mitigation ranking is needed.
- Use `distributed-training-profiler` when the job completes but throughput, MFU, or scaling efficiency is poor.
- Use `scheduler-diagnoser` when the job never starts because pods or tasks remain pending.
- Use `node-health-triage` when logs show ECC/Xid errors, node NotReady, GPU fallen off bus, or hardware events.
- Use `ai-infra-oncall-copilot` when the job failure is part of an incident with multiple alerts or unclear escalation.

## Common Mistakes

- Reading only rank 0 logs. In distributed training, the real first error is often on another rank.
- Treating NCCL timeout as a networking root cause before finding which rank stopped participating.
- Fixing the last error in the log instead of the first causally relevant error.
- Ignoring scheduler, node, disk, mount, and container events around the failure time.
- Recommending multiple unrelated fixes without ranking by evidence and confidence.
- Restarting a failed job before checking checkpoint integrity and whether the failure is deterministic.

## Quality Checklist

- [ ] Logs from all ranks/workers are considered, or missing ranks are listed as data gaps.
- [ ] A timestamped timeline separates first error, cascading errors, and orchestrator termination.
- [ ] Root cause includes evidence, confidence, and alternative hypotheses when confidence is not HIGH.
- [ ] Fix recommendations include exact change, verification method, and risk.
- [ ] OOM, NCCL, data, environment, infrastructure, and config explanations are ruled in or out.
- [ ] Prevention guidance is specific to the observed failure mode.
