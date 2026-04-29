---
name: ai-infra-oncall-copilot
description: Use when AI infrastructure on-call alerts fire, multiple alerts coincide, severity is unclear, or escalation ownership is uncertain.
---

# AI Infrastructure Oncall Copilot

## Overview

On-call engineer's companion for AI infrastructure incidents. This skill provides a
structured decision framework for interpreting alerts, prioritizing investigations,
identifying information gaps, and determining escalation paths. It is designed for the
critical first minutes of any incident — when fast, correct triage determines whether
an issue is resolved in minutes or escalates into an outage.

This skill does NOT perform deep domain-specific debugging. Once triage identifies the
affected domain, it hands off to the appropriate specialized skill (training-job-debugger,
serving-incident-triage, node-health-triage, etc.).

## When to Use

**Use this skill when:**

- An alert fires and you need to determine severity and required response
- Multiple alerts fire simultaneously and you need to prioritize
- You are unsure whether an alert requires immediate action or can wait
- You need to determine the correct escalation path for an incident
- You are in the first 15 minutes of any incident and need structured triage
- You need to correlate multiple alerts to identify a single root cause
- You need to draft incident communication for stakeholders

**Do NOT use this skill for:**

- Deep debugging of training job failures → use `training-job-debugger`
- Detailed serving/inference incident analysis → use `serving-incident-triage`
- GPU or node hardware diagnostics → use `node-health-triage`
- Capacity planning or cost analysis → use `gpu-capacity-planner` or `gpu-cost-attributor`
- Deep network topology debugging → escalate to the network team or a dedicated network runbook
- Post-incident review or analysis → use appropriate postmortem tooling

## Inputs

### 1. Alert Details (required)

| Field              | Description                                      | Example                                    |
|--------------------|--------------------------------------------------|--------------------------------------------|
| Alert name         | Name or ID of the firing alert                   | `GPUNodeNotReady`                          |
| Source             | Monitoring system that generated the alert        | Prometheus, Datadog, PagerDuty             |
| Severity           | Alert-defined severity (may differ from incident) | critical, warning, info                    |
| Message            | Alert body / description                         | "Node gpu-worker-07 NotReady for >5min"    |
| Affected component | Infrastructure component involved                 | GPU node, scheduler, serving endpoint      |
| Trigger condition  | Threshold or condition that fired the alert       | `node_status != Ready for 300s`            |
| Timestamp          | When the alert fired                             | 2025-01-15T03:42:00Z                      |

### 2. Dashboard Summary (required)

Key metrics snapshot at the time of the alert:

- Error rates (API errors, job failures, node failures)
- Latency percentiles (p50, p95, p99) for serving endpoints
- Resource utilization (GPU, CPU, memory, disk, network)
- Job status summary (running, queued, failed, succeeded)
- Cluster health (nodes ready vs total, pod scheduling rate)

### 3. Recent Changes (required)

Deployments, configuration changes, and infrastructure updates in the last 24 hours:

- Application deployments (what, when, who, rollback available?)
- Infrastructure changes (node additions/removals, driver updates, kernel patches)
- Configuration changes (scheduler policies, resource quotas, autoscaler settings)
- External changes (cloud provider maintenance, network changes)

### 4. Current Incidents (required)

Any ongoing incidents that may be related:

- Active incident IDs and summaries
- Affected components and current status
- Timeline of ongoing mitigation efforts

### 5. Runbook References (optional)

Links to relevant runbooks for the affected component or alert type.

## The Process (Phased Workflow)

### Phase 1 — Alert Interpretation

Parse the alert and establish what is actually happening before taking any action.

**Step 1.1: Identify the symptom**

- What component is affected?
- What is the symptom (not the cause)? Node down, latency high, jobs failing, etc.
- What threshold was breached? By how much?
- When did it start? Is it ongoing or resolved?

**Step 1.2: Check for known patterns**

- Does this alert match a known failure mode?
- Has this exact alert fired before? Check recent alert history.
- Is there a runbook for this alert? If yes, follow it.

**Step 1.3: Correlate alerts**

- Are other alerts firing at the same time?
- Do the alerts share a common component (same node, same cluster, same network segment)?
- Can multiple alerts be explained by a single root cause?

> **Rule: Correlated alerts are usually one incident, not many.** If GPU node goes
> NotReady AND training jobs fail AND scheduler queue spikes — that is one incident
> (node failure), not three.

**Step 1.4: Map to component category**

Classify the alert into one of these AI infrastructure categories:

| Category      | Examples                                              |
|---------------|-------------------------------------------------------|
| Hardware      | GPU failure, node NotReady, NVLink error, disk failure |
| Platform      | Scheduler deadlock, autoscaler failure, etcd issues    |
| Serving       | Latency spike, endpoint errors, model loading failure  |
| Training      | Job failure, NCCL timeout, checkpoint corruption       |
| Storage       | Disk full, NFS mount failure, object store errors      |
| Network       | NCCL timeout, DNS failure, load balancer issues        |
| Cost/Budget   | Budget threshold exceeded, spot instance preemption    |
| Security      | Certificate expiry, auth failure, policy violation     |

### Phase 2 — Severity Assessment

Assign an incident severity based on customer and business impact, not alert severity.

**Severity Definitions:**

| Level | Name         | Criteria                                        | Response Time | Update Cadence |
|-------|--------------|-------------------------------------------------|---------------|----------------|
| SEV1  | Critical     | Customer-facing outage, data loss risk           | Immediate     | Every 15 min   |
| SEV2  | Degraded     | Customer-facing degradation, significant capacity loss | < 15 min  | Every 30 min   |
| SEV3  | Internal     | Internal impact only, no customer-visible effect | < 1 hour      | Daily           |
| SEV4  | Informational| No immediate impact, proactive investigation     | Next business day | As needed   |

**Decision checklist:**

```
[ ] Are customers currently affected? (Yes → SEV1 or SEV2)
[ ] Is there risk of customer impact if unaddressed? (Yes → SEV2 minimum)
[ ] Is data at risk? (Yes → SEV1)
[ ] How many users/jobs/services are affected? (Broad → higher severity)
[ ] Is there a workaround? (No → higher severity)
[ ] Is the issue spreading? (Yes → higher severity)
```

**Immediate action required if:**

- Any SEV1 or SEV2 incident
- Alert indicates cascading failure (multiple components failing in sequence)
- Alert involves data integrity (checkpoint corruption, storage failure)
- Alert involves security (certificate expiry, unauthorized access)

### Phase 3 — Investigation Prioritization

Build an ordered investigation checklist. Start broad, narrow down.

**Step 3.1: First-response commands**

Run these within the first 2 minutes to establish baseline understanding:

```bash
# Cluster health
kubectl get nodes -o wide
kubectl get pods -A --field-selector=status.phase!=Running

# GPU health (on affected node)
nvidia-smi
nvidia-smi -q -d ECC,POWER,TEMPERATURE

# System health (on affected node)
dmesg -T | tail -50
uptime
df -h
free -h

# Recent events
kubectl get events -A --sort-by=.lastTimestamp | tail -30
```

**Step 3.2: Check the most recent change**

> **Rule: The most recent change is the most likely cause.** Always check what changed
> in the last 24 hours before going deeper.

```bash
# Recent deployments
kubectl rollout history deployment -A
helm history <release> -n <namespace>

# Recent config changes
kubectl get configmaps -A --sort-by=.metadata.creationTimestamp | tail -10

# Git history for infra-as-code
git log --oneline --since="24 hours ago"
```

**Step 3.3: Identify information gaps**

For each gap, specify:

- What information is missing
- Why it matters for triage
- Exact command or query to obtain it
- Who to ask if the command is insufficient

**Step 3.4: Map to specialized skill**

Based on Phase 1 classification, identify which specialized skill should handle
the deep-dive investigation:

| Component Category | Specialized Skill            |
|--------------------|------------------------------|
| GPU / Node hardware | `node-health-triage`        |
| Training job       | `training-job-debugger`      |
| Serving / inference | `serving-incident-triage`   |
| Scheduler / platform | `scheduler-diagnoser` |
| Network            | Escalate to network team     |
| Storage            | Escalate to storage team     |
| Cost / budget      | `gpu-cost-attributor`        |

### Phase 4 — Response Coordination

Coordinate the response: mitigate, escalate, communicate.

**Step 4.1: Immediate mitigation**

> **Rule: Mitigate first, investigate second.** Stop the bleeding before
> understanding the full picture.

Common immediate actions:

- **Node failure:** Cordon the node (`kubectl cordon <node>`), drain if safe
- **Serving latency:** Scale up replicas, shift traffic, enable circuit breaker
- **Training job failure:** Check if checkpoint exists, do NOT restart until cause is known
- **Scheduler deadlock:** Check for resource quota exhaustion, pending pods
- **Storage full:** Identify and clean large/orphaned files, expand volume if possible
- **Certificate expiry:** Rotate certificate immediately

**Step 4.2: Escalation**

Escalation hierarchy:

```
Oncall engineer (you)
  → Oncall lead (if no progress in 15 min, or SEV1)
    → Domain expert (for specialized investigation)
      → Engineering management (SEV1 only, or extended outage)
```

**Escalation criteria:**

- Escalate immediately for SEV1
- Escalate if no progress within 15 minutes of investigation
- Escalate if the issue is outside your domain expertise
- Escalate if multiple teams need to coordinate
- When in doubt, escalate early — a false alarm costs less than a delayed response

**Step 4.3: Communication**

Draft a status update using the appropriate template (see Output Format).

**Step 4.4: Follow-up checkpoints**

Set reminders based on severity:

- SEV1: Check status every 15 minutes, update stakeholders
- SEV2: Check status every 30 minutes, update stakeholders
- SEV3: Check status at end of shift, update ticket
- All: Document actions taken, findings, and decisions in the incident channel

## Output Format

```markdown
# Oncall Triage Report

## Alert Summary
- **Alert:** [alert name]
- **Severity:** [SEV1/SEV2/SEV3/SEV4]
- **Component:** [affected component]
- **Time:** [when alert fired]
- **Customer Impact:** [none / degraded / outage] — [details]

## Correlation
- [List of correlated alerts and why they are linked]
- **Root cause hypothesis:** [single sentence]

## Immediate Actions
1. [Action 1 — e.g., cordon affected node]
2. [Action 2 — e.g., check checkpoint status for affected jobs]
3. [Action 3 — e.g., scale serving replicas]

## Investigation Checklist
- [ ] [Check 1 + command to run]
- [ ] [Check 2 + command to run]
- [ ] [Check 3 + command to run]

## Information Gaps
| Gap | Why It Matters | How to Get It |
|-----|---------------|---------------|
| [missing info] | [relevance] | [command or contact] |

## Escalation
- **Escalate to:** [team or person]
- **When:** [criteria — e.g., if node does not recover in 10 min]
- **Contact:** [slack channel, phone, pager]

## Domain Skill Handoff
- **Skill:** [specialized skill name]
- **Reason:** [why this skill is needed for deep-dive]
- **Context to pass:** [summary of findings so far]

## Communication
**Status update draft:**

> **[SEV level] — [Component] — [Summary]**
>
> **Impact:** [who/what is affected]
> **Status:** [investigating / mitigating / resolved]
> **Next update:** [time]
> **Incident lead:** [name]
```

## Examples

### Example: Correlated Multi-Alert Incident

**Scenario:** Three alerts fire within 2 minutes:

1. `GPUNodeNotReady` — Node `gpu-worker-07` is NotReady (critical)
2. `TrainingJobFailed` — Job `llm-finetune-exp42` failed on `gpu-worker-07` (warning)
3. `SchedulerQueueDepthHigh` — Pending pod queue > 50 (warning)

**Phase 1 — Alert Interpretation:**

These three alerts correlate to a single incident. The causal chain:

```
gpu-worker-07 goes NotReady
  → Training job running on that node fails (pod evicted)
    → Freed GPU capacity disappears from scheduler
      → Pending jobs cannot be scheduled → queue spikes
```

This is one incident: a node failure. Not three separate problems.

**Phase 2 — Severity Assessment:**

- Customer impact: Training jobs are delayed but not serving traffic. No customer-facing outage.
- Scope: One node out of N. Capacity reduced but not eliminated.
- Data risk: Need to verify training checkpoint status.
- Assessment: **SEV2** — significant capacity degradation, jobs affected, but no external outage.

**Phase 3 — Investigation Prioritization:**

```bash
# 1. Check node status
kubectl describe node gpu-worker-07

# 2. Check GPU health
ssh gpu-worker-07 "nvidia-smi; dmesg -T | grep -i 'gpu\|nvrm\|xid' | tail -20"

# 3. Check job checkpoint
kubectl logs llm-finetune-exp42-pod --previous | grep -i checkpoint

# 4. Check scheduler state
kubectl get pods -A --field-selector=status.phase=Pending | wc -l

# 5. Check recent changes
kubectl get events --field-selector involvedObject.name=gpu-worker-07 --sort-by=.lastTimestamp
```

**Phase 4 — Response Coordination:**

Immediate actions:
1. Cordon node: `kubectl cordon gpu-worker-07`
2. Check if training job has a recent checkpoint before restarting
3. Monitor scheduler queue — it should drain as other nodes pick up work

Escalation:
- Hand off GPU diagnostics to `node-health-triage` skill
- Hand off job recovery to `training-job-debugger` skill
- If node does not recover in 15 min, escalate to oncall lead

Communication:

> **SEV2 — GPU Node Failure — gpu-worker-07 NotReady**
>
> **Impact:** 1 training job failed, scheduler queue elevated. No serving impact.
> **Status:** Investigating. Node cordoned. Checking GPU health and job checkpoints.
> **Next update:** 30 minutes
> **Incident lead:** [oncall name]

### Example: Ambiguous Single Alert

**Scenario:** A single alert fires:

- `ServingLatencyP99High` — p99 latency > 500ms for model endpoint `/v1/completions` (warning)

**Phase 1:** Single alert, serving category. Check for correlated alerts — none found.
Check if this is a known pattern (e.g., cold start after deployment, traffic spike).

**Phase 2:** Potential customer impact — serving endpoint is customer-facing.
Assess: **SEV2** if latency is sustained and affecting users, **SEV3** if transient.

**Phase 3:**
```bash
# Check if a deployment happened recently
kubectl rollout history deployment serving-completions -n serving

# Check current replica count and pod health
kubectl get pods -n serving -l app=serving-completions

# Check if traffic spiked
# (query prometheus/grafana for request rate)

# Check GPU utilization on serving nodes
kubectl top nodes -l role=serving
```

**Phase 4:** If caused by recent deployment → rollback. If caused by traffic spike → scale up.
Hand off to `serving-incident-triage` for deeper analysis.

## Key Principles

1. **Mitigate first, investigate second.** Stop the bleeding. A quick mitigation
   (cordon a node, scale up replicas, rollback a deploy) buys you time to investigate
   without ongoing customer impact.

2. **Correlated alerts are usually one incident.** When multiple alerts fire together,
   look for a single root cause before treating them independently. This is especially
   true in AI infrastructure where hardware failures cascade through the stack.

3. **Most recent change is most likely cause.** Before diving into deep diagnostics,
   check what changed in the last 24 hours. Deployments, config changes, and infra
   updates explain the majority of incidents.

4. **When in doubt, escalate early.** A false escalation costs a few minutes of
   someone's time. A delayed escalation can cost hours of outage. Err on the side
   of over-communication.

5. **Document everything as you go.** Your investigation notes become the postmortem
   timeline. Write down what you checked, what you found, and what you decided — in
   real time, not after the fact.

6. **Time-box investigation.** If you have made no progress in 15 minutes, escalate.
   Fresh eyes and different expertise often break through faster than persistence.

7. **Alert fatigue management.** If more than 20 alerts fire simultaneously, do NOT
   try to address each one. Focus on the highest-severity alert and look for a common
   root cause. Most of those 20 alerts are symptoms of 1-2 underlying problems.

## Domain Knowledge

### AI Infrastructure Alert Categories

| Category    | Typical Alerts                                                    |
|-------------|-------------------------------------------------------------------|
| Hardware    | GPU Xid errors, ECC errors, node NotReady, NVLink down, PSU failure |
| Platform    | Scheduler queue depth, etcd latency, API server errors, autoscaler lag |
| Serving     | p99 latency, error rate, model load failure, OOM kill              |
| Training    | Job failure, NCCL timeout, gradient NaN, checkpoint write failure  |
| Storage     | Disk utilization, NFS mount stale, object store 5xx, IOPS limit   |
| Network     | Packet loss, RDMA errors, DNS timeout, InfiniBand link flap       |
| Cost        | Budget threshold, spot preemption, idle GPU, over-provisioning     |
| Security    | Cert expiry, RBAC denial, image pull auth failure, audit anomaly   |

### Common Oncall Scenarios

**Node failure cascade:** One node fails → pods evicted → scheduler pressure increases
→ other nodes become overloaded → more failures. Mitigation: cordon failed node
immediately, verify remaining cluster capacity.

**NCCL timeout storm:** Distributed training job loses communication between ranks.
Usually caused by: network partition, NVLink failure, one slow/dead GPU, or InfiniBand
flap. All ranks report timeout but only one is the actual source.

**Serving latency spike:** Sudden p99 increase. Common causes: model reload, cold start
after scale-up, traffic spike, GPU memory pressure, noisy neighbor. Check if deployment
just happened.

**Scheduler deadlock:** Pods stuck in Pending indefinitely. Common causes: resource quota
exhausted, node affinity unsatisfiable, PVC binding failure, priority preemption loop.

**Storage full:** Training checkpoints and logs fill disk. Usually /tmp, /var/log, or
shared NFS. Can cascade to node NotReady if kubelet disk pressure threshold is hit.

**Certificate expiry:** TLS certificates for internal services expire. Causes cascading
auth failures across services. Fix: rotate immediately, then set up monitoring.

### Escalation Hierarchy

```
L1: Oncall engineer
    - First responder. Triage, mitigate, escalate.
    - Owns the incident for SEV3/SEV4.

L2: Oncall lead
    - Coordinates response for SEV1/SEV2.
    - Brings in domain experts as needed.

L3: Domain expert
    - Deep expertise in specific area (GPU, networking, scheduler, etc.).
    - Called in by oncall lead for targeted investigation.

L4: Engineering management
    - Notified for SEV1.
    - Handles customer communication and resource allocation.
```

### Communication Cadence

| Severity | Internal Update | Customer Update | Escalation Trigger        |
|----------|----------------|-----------------|---------------------------|
| SEV1     | Every 15 min   | Every 15 min    | Immediate to oncall lead  |
| SEV2     | Every 30 min   | Every 30 min    | If no progress in 15 min  |
| SEV3     | Daily          | N/A             | If becomes customer-facing |
| SEV4     | As needed      | N/A             | If severity increases      |

### Cross-Domain Incident Patterns

When alerts span multiple categories, use these heuristics:

- **Training failure + node issue + network alert** = likely hardware or network, not software
- **Serving latency + high GPU util + no traffic change** = likely model or resource issue
- **Multiple job failures + same node** = likely node problem, not job problem
- **Scheduler queue + no node issues** = likely quota, affinity, or config problem
- **Storage alerts + job failures** = likely disk full causing checkpoint write failures

### Useful First Commands Reference

```bash
# Cluster overview
kubectl get nodes -o wide
kubectl top nodes
kubectl get pods -A --field-selector=status.phase!=Running

# GPU health
nvidia-smi
nvidia-smi -q -d ECC,POWER,TEMPERATURE,PERFORMANCE

# System logs
dmesg -T | tail -50
journalctl -u kubelet --since "30 min ago" --no-pager | tail -50

# Recent events
kubectl get events -A --sort-by=.lastTimestamp | tail -30

# Network
ping -c 3 <peer-node>
ibstat  # InfiniBand status if applicable

# Storage
df -h
du -sh /var/log/* | sort -rh | head -10
```

## Related Skills

- Use `serving-incident-triage` when the incident is customer-facing inference, serving availability, or acute latency/error impact.
- Use `training-job-debugger` when the primary symptom is a failed, hung, restarted, or numerically unstable training job.
- Use `node-health-triage` when node readiness, GPU Xid/ECC, thermal, PCIe, NVLink, or hardware alerts appear.
- Use `scheduler-diagnoser` when jobs are pending, queues spike, or placement policy is suspected.
- Use `gpu-capacity-planner`, `gpu-cost-attributor`, `autoscaling-reviewer`, or `access-policy-reviewer` after the incident when the follow-up work is planning, cost, scaling, or governance.

## Common Mistakes

- Treating every alert as a separate incident instead of looking for one shared cause.
- Using alert severity as incident severity without checking customer impact and data risk.
- Spending more than 15 minutes investigating without escalation or a clear mitigation.
- Restarting failed training jobs before checking checkpoints and preserving evidence.
- Waiting for a full root cause before sending the first stakeholder update.
- Handing off to a specialized skill without passing context, evidence, confidence, and remaining gaps.

## Quality Checklist

- [ ] Alert summary states symptom, affected component, start time, and current status.
- [ ] Correlated alerts are grouped into one incident hypothesis where evidence supports it.
- [ ] Severity is based on impact, data risk, spread, workaround, and customer visibility.
- [ ] Immediate actions are time-boxed, reversible when possible, and tied to mitigation goals.
- [ ] Escalation owner, trigger, and communication cadence are explicit.
- [ ] Domain skill handoff includes evidence, confidence, actions already taken, and open questions.
