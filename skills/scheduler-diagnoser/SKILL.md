---
name: scheduler-diagnoser
description: Use when jobs are stuck pending, scheduling is anomalous, or queue backlog is spiking in K8s/Slurm/Ray/Volcano clusters.
---

# Scheduler Diagnoser

## Overview

Diagnoses why jobs are stuck in pending state or scheduling is misbehaving across Kubernetes, Slurm, Ray, and Volcano clusters. Walks through a structured root-cause investigation covering resource availability, policy conflicts, affinity/anti-affinity issues, and scheduler health. Produces a prioritized action plan with confidence-rated root causes.

## When to Use

**Trigger conditions:**
- Jobs stuck in Pending for longer than expected (e.g., >5 minutes for standard workloads, >15 minutes for large GPU jobs)
- Sudden spike in queue backlog with no clear cause
- Scheduling latency degradation (p99 scheduling time increasing)
- Jobs landing on wrong node pools (e.g., CPU jobs on GPU nodes or vice versa)
- Post-scheduler-upgrade behavior changes
- Gang-scheduling deadlocks (Volcano/Kueue)
- Preemption storms — high-priority jobs continuously evicting lower-priority work

**Do NOT use for:**
- Node hardware failures (use node-health-triage)
- Training job crashes after scheduling (use training-job-debugger)
- Network connectivity issues between scheduled pods (escalate to the network team or a dedicated network runbook)
- Container image pull failures (not a scheduling problem)

## Inputs

Gather as many of the following as available before starting diagnosis. Missing inputs are acceptable — the process will note gaps and work around them.

### 1. Pending Job List
What: Job names, requested resources, wait time, priority class.
Source:
- **K8s:** `kubectl get pods --field-selector=status.phase=Pending -o wide --all-namespaces`
- **Slurm:** `squeue --state=PENDING --format="%i %j %u %T %r %P %l %D %C %m %b %p"`
- **Ray:** `ray status` or Ray Dashboard pending placement groups
- **Volcano:** `kubectl get podgroup -A` and `kubectl get queue -A`

### 2. Scheduler Event Logs
What: Scheduling decisions, failures, retries, filter/score plugin results.
Source:
- **K8s:** `kubectl logs -n kube-system -l component=kube-scheduler --tail=1000`
- **K8s events:** `kubectl get events --field-selector reason=FailedScheduling -A`
- **Slurm:** `/var/log/slurm/sched.log` or `scontrol show config | grep SchedulerLogFile`
- **Volcano:** `kubectl logs -n volcano-system -l app=volcano-scheduler`

### 3. Queue Metrics
What: Queue depth, throughput (jobs scheduled/min), scheduling latency percentiles.
Source:
- **K8s:** Scheduler metrics endpoint (`:10259/metrics`) — look for `scheduler_pending_pods`, `scheduler_scheduling_attempt_duration_seconds`, `scheduler_schedule_attempts_total`
- **Slurm:** `sdiag` for scheduling cycle stats
- **Volcano:** Volcano metrics endpoint

### 4. Node Pool Status
What: Available and allocatable resources per node, conditions, taints.
Source:
- **K8s:** `kubectl describe nodes` or `kubectl get nodes -o json` — focus on `.status.allocatable` vs `.status.capacity` and existing pod resource consumption
- **Slurm:** `sinfo -N -l` and `scontrol show node`

### 5. Scheduling Policies
What: Priority classes, preemption rules, affinity/anti-affinity, taints/tolerations, ResourceQuotas, LimitRanges, PodDisruptionBudgets, topology spread constraints.
Source:
- **K8s:** `kubectl get priorityclasses`, `kubectl get resourcequotas -A`, `kubectl get limitranges -A`, pod spec YAML
- **Slurm:** `sacctmgr show qos`, partition configs
- **Volcano:** Queue weights, reclaimable settings

### 6. Recent Changes (Optional but Valuable)
What: Scheduler version upgrades, policy changes, node pool additions/removals, new workload types.
Source: Git history, change management system, `kubectl rollout history`, Terraform/Pulumi state diffs.

## The Process (Phased Workflow)

### Phase 1: Symptom Classification

**Goal:** Understand what is stuck and establish the scope of the problem.

Steps:
1. List all pending jobs with their wait durations, requested resources, and priority classes.
2. Group pending jobs by pattern:
   - Same resource request profile (e.g., all requesting 8x A100)?
   - Same namespace or queue?
   - Same priority class?
   - Same node selector or affinity rules?
3. Determine scope:
   - **Broad:** All jobs across all queues are affected → likely cluster-wide resource issue or scheduler health problem.
   - **Narrow:** Only specific job type or queue → likely policy or resource-specific issue.
4. Determine onset:
   - **Sudden:** Correlate with a specific event (deploy, node drain, config change).
   - **Gradual:** Likely resource exhaustion, growing demand, or fragmentation.
5. Check for FailedScheduling events and extract the reason strings:
   ```
   kubectl get events --field-selector reason=FailedScheduling -A --sort-by='.lastTimestamp' | tail -50
   ```
6. Record the primary symptom category:
   - `RESOURCE_EXHAUSTION` — not enough CPU/memory/GPU
   - `POLICY_BLOCK` — affinity, taint, quota, or topology constraint preventing placement
   - `SCHEDULER_UNHEALTHY` — scheduler not processing queue
   - `FRAGMENTATION` — resources exist but are scattered across nodes in unusable chunks
   - `DEADLOCK` — gang-scheduling or preemption creating circular dependency

### Phase 2: Resource Gap Analysis

**Goal:** Determine if there are enough physical resources to satisfy pending requests.

Steps:
1. For each pending job, extract the resource request:
   ```
   kubectl get pod <pod> -o jsonpath='{.spec.containers[*].resources.requests}'
   ```
2. For each node, compute available resources:
   ```
   Available = Allocatable - Sum(running pod requests) - system reserved
   ```
   Use `kubectl describe node <node>` and check the "Allocated resources" section.
3. Perform per-node fit check — can any single node satisfy the largest pending request?
4. Check for resource fragmentation:
   - Example: 4 nodes each have 2 free GPUs, but a job needs 8 GPUs on one node.
   - Fragmentation ratio = total free resources / largest contiguous block.
5. Check for resource hoarding:
   - Pods with large requests but low actual utilization (requests >> usage).
   - Jobs in completed/failed state still holding resources.
   - DaemonSets or system pods consuming unexpected resources.
6. GPU-specific checks:
   - `nvidia.com/gpu` is non-shareable by default — one pod per GPU.
   - MIG (Multi-Instance GPU) changes resource names (e.g., `nvidia.com/mig-3g.20gb`).
   - Check `kubectl describe node | grep nvidia` for GPU allocatable counts.
7. For Slurm: compare `sinfo -N -l` (available resources) against `squeue -t PENDING` (requested resources). Check for `ReqNodeNotAvail`, `Resources`, or `Priority` reasons.

**Decision point:** If resources are genuinely exhausted → root cause is capacity. Skip to Phase 5 with `RESOURCE_EXHAUSTION`. Otherwise continue.

### Phase 3: Policy & Configuration Check

**Goal:** Identify scheduling constraints that prevent placement despite available resources.

Check each of the following in order (most common causes first):

1. **Taint/Toleration Mismatches:**
   ```
   kubectl get nodes -o json | jq '.items[] | {name: .metadata.name, taints: .spec.taints}'
   ```
   Compare against pod tolerations. Common failure: GPU nodes tainted with `nvidia.com/gpu=present:NoSchedule` but pod missing the toleration.

2. **Node Affinity / Node Selector:**
   - Pod requests `nodeSelector: accelerator=a100` but no nodes have that label.
   - `requiredDuringSchedulingIgnoredDuringExecution` is a hard constraint — blocks scheduling.
   - `preferredDuringSchedulingIgnoredDuringExecution` is soft — should not block.

3. **Pod Anti-Affinity:**
   - `requiredDuringSchedulingIgnoredDuringExecution` anti-affinity with `topologyKey: kubernetes.io/hostname` means one pod per node.
   - With limited nodes, this caps replicas at node count.

4. **ResourceQuota / LimitRange:**
   ```
   kubectl describe resourcequota -n <namespace>
   kubectl describe limitrange -n <namespace>
   ```
   Check if namespace has hit its quota ceiling. Look for `Used >= Hard` on any resource.

5. **PriorityClass and Preemption:**
   - Low-priority jobs may be starved by continuous high-priority submissions.
   - If `preemptionPolicy: Never` is set, high-priority jobs won't evict lower ones — they just wait.
   - Check for preemption storms: high-priority job evicts pods, those pods re-queue, get evicted again.

6. **Pod Topology Spread Constraints:**
   - `whenUnsatisfiable: DoNotSchedule` makes this a hard constraint.
   - In small clusters, `maxSkew=1` with `topologyKey: topology.kubernetes.io/zone` can make pods unschedulable if zones are imbalanced.

7. **PodDisruptionBudget (PDB):**
   - PDBs can block preemption if evicting a pod would violate the budget.
   - Check: `kubectl get pdb -A`

8. **Volcano / Kueue Gang Scheduling:**
   - Gang-scheduling requires ALL pods in a group to be schedulable simultaneously.
   - If the cluster can fit 6 of 8 required pods, none get scheduled → deadlock.
   - Check PodGroup status: `kubectl get podgroup -A -o yaml`

### Phase 4: Scheduler Health Check

**Goal:** Verify the scheduler itself is healthy and processing the queue.

Steps:
1. **Scheduler pod status:**
   ```
   kubectl get pods -n kube-system -l component=kube-scheduler
   ```
   Check for restarts, OOMKills, CrashLoopBackOff.

2. **Leader election (HA setups):**
   ```
   kubectl get lease -n kube-system kube-scheduler
   ```
   Verify a leader is elected and the lease is recent.

3. **Scheduling throughput:**
   Compare `scheduler_schedule_attempts_total` rate against baseline. A sudden drop means the scheduler is stuck or slow.

4. **Scheduling errors:**
   Check `scheduler_schedule_attempts_total{result="error"}` — these indicate scheduler-internal failures, not just unschedulable pods.

5. **Plugin and webhook latency:**
   - Scheduler extender timeouts: check `scheduler_extender_request_duration_seconds`.
   - Mutating/validating webhooks can delay pod admission (not scheduling directly, but adds to perceived latency).
   - Check for webhook failures: `kubectl get events -A | grep -i webhook`

6. **API server responsiveness:**
   - Scheduler depends on API server for node/pod info. If API server is slow, scheduling is slow.
   - Check: `kubectl get --raw /healthz` and API server latency metrics.

7. **Slurm-specific:**
   - `scontrol show config | grep SchedulerType` — verify expected scheduler (backfill, etc.).
   - `sdiag` — check scheduling cycle time, last cycle, backfill stats.
   - If backfill depth is too low, long-running jobs block shorter ones.

**Decision point:** If scheduler is unhealthy → root cause is `SCHEDULER_UNHEALTHY`. Fix scheduler first, then re-evaluate pending jobs.

### Phase 5: Root Cause & Fix

**Goal:** Synthesize findings into an actionable diagnosis.

Steps:
1. Classify the root cause into one of:
   - `RESOURCE_EXHAUSTION` — insufficient cluster capacity
   - `RESOURCE_FRAGMENTATION` — resources exist but are not contiguous
   - `TAINT_TOLERATION_MISMATCH` — pod missing required toleration
   - `AFFINITY_CONFLICT` — node affinity/selector has no matching nodes
   - `ANTI_AFFINITY_OVERCONSTRAINT` — anti-affinity rules too strict for cluster size
   - `QUOTA_EXCEEDED` — namespace ResourceQuota hit
   - `PRIORITY_STARVATION` — low-priority jobs blocked by continuous high-priority work
   - `GANG_SCHEDULING_DEADLOCK` — all-or-nothing scheduling cannot be satisfied
   - `TOPOLOGY_CONSTRAINT_VIOLATION` — topology spread prevents placement
   - `SCHEDULER_FAILURE` — scheduler pod unhealthy or leader election failed
   - `SCHEDULER_PERFORMANCE` — scheduler healthy but throughput degraded
   - `PREEMPTION_STORM` — cascading eviction-reschedule cycles
   - `CONFIGURATION_DRIFT` — working config changed (node labels, taints, policies)

2. Assign confidence: HIGH (direct evidence), MEDIUM (strong circumstantial), LOW (hypothesis needing validation).

3. Generate prioritized fix actions with:
   - Expected impact (how many jobs unblocked)
   - Risk level (can this make things worse?)
   - Estimated time to resolution
   - Rollback plan

4. Identify prevention measures for each root cause.

## Output Format

```markdown
# Scheduler Diagnosis Report

## Summary
- **Pending jobs:** <count>
- **Longest wait:** <duration>
- **Affected scope:** <all queues | specific queue/namespace>
- **Root cause category:** <from classification list>
- **Onset:** <timestamp or "gradual since...">

## Symptom Analysis

| Job / Pod | Namespace | Wait Time | Requested Resources | FailedScheduling Reason |
|-----------|-----------|-----------|---------------------|------------------------|
| ...       | ...       | ...       | ...                 | ...                    |

## Root Cause

**Primary:** <root cause description>
**Evidence:**
- <evidence item 1>
- <evidence item 2>
**Confidence:** HIGH | MEDIUM | LOW

**Contributing Factors:**
- <any secondary issues that compound the problem>

## Recommended Actions

| Priority | Action | Impact | Risk | ETA | Rollback |
|----------|--------|--------|------|-----|----------|
| P0       | ...    | ...    | ...  | ... | ...      |
| P1       | ...    | ...    | ...  | ... | ...      |

## Prevention

- <measure 1>
- <measure 2>

## Data Gaps

- <any inputs that were missing and would improve confidence>
```

## Examples

### Example: GPU Jobs Stuck Pending After Node Pool Migration

**Scenario:** A team migrated their GPU node pool from `gpu-pool-v1` to `gpu-pool-v2` (upgrading from A100-40GB to A100-80GB). After migration, all GPU training jobs are stuck Pending. CPU jobs schedule normally.

**Phase 1 — Symptom Classification:**

Pending job listing shows 12 pods pending, all requesting `nvidia.com/gpu: 8`, all with wait time >45 minutes. All are in the `training` namespace. CPU pods in other namespaces are scheduling normally. Onset was sudden, correlating with the node pool migration completed at 14:30 UTC.

FailedScheduling events show:
```
0/24 nodes are available: 8 node(s) had untolerated taint {gpu-pool=v2:NoSchedule},
16 node(s) didn't match Pod's node affinity/selector.
```

Classification: `POLICY_BLOCK` — narrow scope (GPU jobs only), sudden onset.

**Phase 2 — Resource Gap Analysis:**

New GPU nodes show 8x A100-80GB available per node (8 nodes total = 64 GPUs). No resource exhaustion — capacity increased with migration. Resources are available but jobs cannot land on them.

**Phase 3 — Policy & Configuration Check:**

Investigation reveals two issues:

1. **Taint mismatch:** New nodes have taint `gpu-pool=v2:NoSchedule`. Job pods have toleration for `gpu-pool=v1:NoSchedule` (hardcoded in Helm chart values).

2. **Node selector mismatch:** Jobs specify `nodeSelector: accelerator=a100-40gb`. New nodes are labeled `accelerator=a100-80gb`.

Old `gpu-pool-v1` nodes have been cordoned and drained — they exist but have no capacity.

**Phase 4 — Scheduler Health Check:**

Scheduler is healthy. Scheduling throughput is normal for CPU pods. The scheduler correctly identifies that no nodes satisfy the GPU pod constraints — this is working as designed.

**Phase 5 — Root Cause & Fix:**

```markdown
# Scheduler Diagnosis Report

## Summary
- **Pending jobs:** 12
- **Longest wait:** 47 minutes
- **Affected scope:** training namespace, GPU workloads only
- **Root cause category:** CONFIGURATION_DRIFT (TAINT_TOLERATION_MISMATCH + AFFINITY_CONFLICT)
- **Onset:** 14:30 UTC (node pool migration)

## Symptom Analysis

| Job / Pod               | Namespace | Wait Time | Requested Resources  | FailedScheduling Reason              |
|-------------------------|-----------|-----------|----------------------|--------------------------------------|
| llm-finetune-a-worker-0 | training  | 47m       | 8 GPU, 96Gi, 24 CPU  | untolerated taint, node affinity     |
| llm-finetune-a-worker-1 | training  | 47m       | 8 GPU, 96Gi, 24 CPU  | untolerated taint, node affinity     |
| diffusion-train-0       | training  | 38m       | 4 GPU, 64Gi, 16 CPU  | untolerated taint, node affinity     |
| ...                     | ...       | ...       | ...                  | ...                                  |

## Root Cause

**Primary:** Node pool migration changed taints and labels without updating workload
tolerations and node selectors. New nodes have taint `gpu-pool=v2:NoSchedule` and label
`accelerator=a100-80gb`, but all GPU job templates still reference the old taint
`gpu-pool=v1:NoSchedule` and old label `accelerator=a100-40gb`.

**Evidence:**
- FailedScheduling events explicitly cite untolerated taint and node affinity mismatch
- Timing correlates exactly with node pool migration at 14:30 UTC
- All 12 pending pods share the same taint/label constraints
- GPU nodes have 64 GPUs allocatable, 0 allocated — resources are available

**Confidence:** HIGH

## Recommended Actions

| Priority | Action | Impact | Risk | ETA | Rollback |
|----------|--------|--------|------|-----|----------|
| P0 | Update Helm chart: change toleration to `gpu-pool=v2:NoSchedule` and nodeSelector to `accelerator=a100-80gb`, redeploy jobs | Unblocks all 12 pending jobs | Low — label/taint change is well-understood | 15 min | Revert Helm values |
| P1 | Add both tolerations (`v1` and `v2`) during migration transition period for any remaining job templates | Prevents breakage if rollback needed | Low | 30 min | Remove dual toleration |
| P2 | Add node pool migration to runbook with pre-migration checklist including workload constraint audit | Prevents recurrence | None | 1 hour | N/A |

## Prevention

- Add a pre-migration check that scans all workload specs for references to old node
  pool taints and labels before draining old pool
- Use generic labels (e.g., `accelerator=a100` without size suffix) and manage
  scheduling via resource names instead
- Implement a CI check that validates pod specs against current cluster node labels/taints

## Data Gaps

- None — all inputs were available and diagnosis is high-confidence
```

## Key Principles

- **Check simple things first.** Resource exhaustion and node NotReady states account for the majority of scheduling issues. Verify these before diving into complex policy analysis.
- **Scheduling issues cascade.** One root cause produces multiple symptoms. Find the single root cause rather than chasing each symptom independently.
- **Time correlation is critical.** Always ask: what changed when the problem started? Check deploys, node changes, config updates, and scheduler upgrades in that window.
- **Don't assume scheduler bug.** Configuration errors are 10x more common than scheduler bugs. Exhaust configuration explanations first.
- **Read the FailedScheduling reason.** Kubernetes tells you exactly why a pod cannot be scheduled. Parse these messages carefully — they point directly at the failing filter plugin.
- **Think in the scheduler's model.** The scheduler sees requests, not utilization. A node with 90% idle CPU but fully committed requests is "full" to the scheduler.

## Domain Knowledge

### Kubernetes Scheduling Cycle
The kube-scheduler processes pods in this order:
1. **Queue** — pods enter the scheduling queue, sorted by priority.
2. **Filter** — each node is tested against hard constraints. Nodes that fail any filter are eliminated. Key filter plugins: `NodeResourcesFit`, `NodeAffinity`, `TaintToleration`, `PodTopologySpread`, `InterPodAffinity`.
3. **Score** — surviving nodes are scored by soft preferences (e.g., `NodeResourcesBalancedAllocation`, `InterPodAffinity` preferred terms). Highest score wins.
4. **Bind** — the selected node is recorded in the pod spec.

If no node passes filtering, the pod gets a `FailedScheduling` event listing which filters failed and on how many nodes.

### Common Filter Failures
- `Insufficient cpu/memory/nvidia.com/gpu` — NodeResourcesFit failed.
- `node(s) had untolerated taint` — TaintToleration failed. Check pod tolerations vs node taints.
- `node(s) didn't match Pod's node affinity/selector` — NodeAffinity failed. Check labels.
- `node(s) didn't satisfy existing pods anti-affinity rules` — InterPodAffinity failed.
- `node(s) didn't match pod topology spread constraints` — PodTopologySpread failed.

### GPU Scheduling
- `nvidia.com/gpu` is an integer, non-shareable extended resource. One GPU per requesting pod.
- MIG (Multi-Instance GPU) exposes resources like `nvidia.com/mig-1g.5gb`, `nvidia.com/mig-3g.20gb`. These are separate resource types.
- GPU topology (NVLink/NVSwitch) is not natively handled by kube-scheduler. Tools like NVIDIA GPU Operator or custom scheduler plugins handle topology-aware placement.
- Time-slicing (GPU sharing) uses device plugin config, not scheduler changes.

### Multi-Scheduler and Extensions
- Scheduler extenders are HTTP webhooks called during filter/score. They add latency — check for timeouts.
- Scheduler plugins (scheduling framework) run in-process and are faster.
- Multiple schedulers can coexist (`schedulerName` in pod spec). Ensure the correct scheduler is targeted.

### Volcano and Kueue
- **Volcano** adds gang-scheduling via PodGroups. A PodGroup with `minMember: N` requires N pods to be simultaneously schedulable. If only N-1 fit, none are scheduled.
- **Kueue** manages job admission via ClusterQueues and LocalQueues. Jobs may be suspended (not pending) waiting for quota — check `kubectl get workloads -A`.
- Gang-scheduling deadlocks occur when multiple PodGroups each need most of the cluster. Neither can fully schedule, so both wait indefinitely. Fix: reduce parallelism or increase capacity.

### Slurm Scheduling
- **Backfill scheduler** is default. It schedules top-priority job first, then backfills shorter/smaller jobs into gaps.
- `Priority` in squeue reason means the job is waiting for higher-priority jobs to clear.
- `Resources` means not enough resources right now.
- `ReqNodeNotAvail` means requested specific nodes that are down/reserved.
- Backfill depth (`bf_max_job_test` in `schedmd.conf`) limits how far down the queue backfill looks. If too low, short jobs behind long queues starve.
- Fair-share scheduling adjusts priority based on historical usage — users who consumed a lot recently get deprioritized.

### Ray Scheduling
- Ray autoscaler provisions nodes based on pending placement groups.
- If autoscaler is disabled or max_workers is reached, pending placement groups wait indefinitely.
- `ray status` shows pending resource demands and available resources.
- Placement group strategies (`STRICT_PACK`, `PACK`, `SPREAD`, `STRICT_SPREAD`) affect schedulability — `STRICT_PACK` requires all bundles on one node.

## Related Skills

- Use `gpu-capacity-planner` when pending jobs are caused by sustained capacity shortage and the next decision is fleet expansion or quota planning.
- Use `node-health-triage` when scheduling symptoms trace back to NotReady nodes, GPU hardware alerts, ECC/Xid errors, or node drains.
- Use `training-job-debugger` when the job scheduled successfully but then failed, hung, or restarted.
- Use `autoscaling-reviewer` when scheduler pressure comes from inference scale-up or replica policy behavior.
- Use `ai-infra-oncall-copilot` when multiple cluster alerts fire and severity or ownership is unclear.

## Common Mistakes

- Assuming the scheduler is broken before reading FailedScheduling events and queue reasons.
- Looking only at total free resources instead of per-node fit and fragmentation.
- Ignoring recent label, taint, quota, priority, or affinity changes.
- Treating K8s, Slurm, Ray, Volcano, and Kueue queue states as interchangeable.
- Recommending preemption without checking blast radius and rollback risk.
- Reporting a root cause without direct evidence and confidence level.

## Quality Checklist

- [ ] Pending jobs are grouped by wait time, resource request, namespace or queue, priority, and onset.
- [ ] FailedScheduling events or scheduler queue reasons are quoted as evidence when available.
- [ ] Resource exhaustion, fragmentation, policy conflict, and scheduler health are each ruled in or out.
- [ ] Root cause includes confidence and any data gaps that could change the conclusion.
- [ ] Recommended actions include impact, risk, ETA, and rollback path.
- [ ] Prevention guidance targets the exact failure mode, not generic scheduling hygiene.
