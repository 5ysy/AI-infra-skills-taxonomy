---
name: serving-incident-triage
description: Use when an inference or model serving service has error spikes, availability drops, CrashLoopBackOff replicas, or acute customer impact.
---

# Serving Incident Triage

## Overview

First-responder skill for inference serving incidents. Quickly triages service anomalies to determine attribution (model, infrastructure, traffic, or dependency), provides immediate mitigation actions, and guides escalation. The goal is to stop the bleeding first, then investigate root cause.

This skill operates under time pressure. Every minute of a serving outage means failed requests, broken SLOs, and customer impact. The workflow is designed to minimize time-to-mitigation, not time-to-root-cause.

## When to Use

**Use this skill when:**
- Error rate spikes — 5xx rates jump above baseline or SLO threshold
- Availability drops below SLO — success rate falls below target (e.g., < 99.9%)
- P99 latency exceeds SLA — tail latency breaches agreed thresholds
- Pods in CrashLoopBackOff or OOMKilled — serving replicas failing to start or being killed
- New model deployment shows issues — errors or degradation after a rollout
- Traffic surge overwhelms capacity — QPS exceeds provisioned throughput

**Do NOT use for:**
- Gradual latency degradation over days/weeks — use `latency-regression-analyzer`
- Capacity planning and scaling policies — use `autoscaling-reviewer`
- Model accuracy or quality regressions — use model evaluation workflows
- Scheduled maintenance or planned rollouts — use deployment checklists

## Inputs

Gather these before starting triage. Missing inputs are acceptable — note gaps and proceed.

1. **Error metrics** — Error rates by type (5xx, timeout, model error), timeline over last 1h and 24h
2. **Latency metrics** — P50, P95, P99 over recent window (15m, 1h), compared to baseline
3. **Pod/container status** — Pod states, restart counts, OOM events, node assignments
4. **Application logs** — Error logs from the serving framework (vLLM, TGI, Triton, TensorRT-LLM, Ray Serve)
5. **Recent deployments** — Model version changes, config updates, infrastructure changes in last 4 hours
6. **Traffic patterns** — QPS timeline, request size distribution, any unusual clients or request shapes

## The Process (Phased Workflow)

### Phase 1 — Impact Assessment

Determine what is broken and how badly. This phase should take under 5 minutes.

**Steps:**

1. **Determine scope**
   - Single model endpoint, single cluster, or global?
   - Check if other models on the same infrastructure are affected
   - If multi-cluster, check if the issue is isolated or widespread

2. **Quantify customer impact**
   - Current error rate (percentage of failed requests)
   - Number of affected users or downstream services
   - Compare to normal baseline — is this 2x or 100x normal error rate?

3. **Check SLO status**
   - Calculate remaining error budget for the current window
   - Classify: within budget / burning fast / already breached
   - If breached, determine when the breach started

4. **Assign severity level**
   - **SEV1**: Complete outage or SLO breached for major endpoint
   - **SEV2**: Partial outage, error budget burning fast, degraded but serving
   - **SEV3**: Elevated errors within budget, single minor endpoint affected
   - **SEV4**: Anomaly detected, no customer impact yet

**Phase 1 output:** One-paragraph impact summary with severity, scope, and SLO status.

### Phase 2 — Quick Attribution

Identify the most likely cause category. Check in this order — recent changes are the most probable culprit.

**Step 1: Recent deployments (last 4 hours)**
```
Check for:
- Model version changes (new weights, new architecture)
- Config changes (batch size, max tokens, KV cache settings)
- Infrastructure changes (node pool updates, driver versions, image updates)
- Scaling policy changes (HPA thresholds, replica counts)
```
If a deployment correlates with the incident start time, this is the primary suspect.

**Step 2: Traffic anomalies**
```
Check for:
- QPS spike above provisioned capacity
- Change in request characteristics (longer prompts, larger batch requests)
- New client sending unusual traffic patterns
- Sudden shift in model/endpoint distribution
```

**Step 3: Infrastructure health**
```
Check for:
- Node failures or evictions
- GPU errors (Xid errors, ECC failures, NVLink issues)
- Network partitions or DNS issues
- Storage (model weight loading failures, NFS/S3 timeouts)
- Resource exhaustion (CPU, memory, disk on host)
```

**Step 4: Dependency health**
```
Check for:
- Tokenizer service availability
- Feature store / embedding store latency
- Model registry accessibility
- Authentication / rate limiting services
- Logging or metrics pipeline backpressure affecting serving
```

**Attribution categories:**
| Category | Typical signals |
|---|---|
| **Model change** | Errors started with deployment, OOM on new model, shape mismatches |
| **Infrastructure** | GPU errors, node failures, network issues, unrelated to deployment |
| **Traffic** | QPS spike precedes errors, queue depth growing, request sizes changed |
| **Dependency** | Upstream timeout errors, specific dependency in error logs |

**Phase 2 output:** Attribution category with supporting evidence (timestamps, log snippets, metric correlations).

### Phase 3 — Immediate Mitigation

Act based on attribution. Prioritize stopping the bleeding over understanding the full root cause.

**Model change — Rollback:**
```
1. Confirm rollback target (previous known-good version)
2. Initiate rollback (canary first if possible)
3. Monitor error rate during rollback
4. Note: Large models (70B+) take 5-15 minutes to load — plan accordingly
5. If rollback not possible, reduce traffic to affected endpoint
```

**Traffic surge — Scale and shed:**
```
1. Increase replica count (manual scale if HPA is too slow)
2. Enable request queue limits to prevent cascade
3. Activate rate limiting on aggressive clients
4. If scaling insufficient, enable graceful degradation:
   - Reduce max output tokens
   - Lower concurrent batch size
   - Route to fallback/smaller model
```

**Pod-level failures — Restart and reschedule:**
```
1. For OOMKilled: Check if memory limits need increase or KV cache needs capping
2. For CrashLoopBackOff: Check logs for startup errors (model load, GPU allocation)
3. Reschedule to different nodes if node-specific issue
4. Cordon affected nodes if GPU hardware error suspected
5. Scale up healthy replicas to compensate
```

**Dependency outage — Circuit-break:**
```
1. Enable circuit breaker for failing dependency
2. Activate fallback path (cached responses, default values)
3. If tokenizer: check if local tokenizer fallback is available
4. If model registry: serving should continue with loaded model
5. Communicate with dependency team for their ETA
```

**Phase 3 output:** List of actions taken with timestamps and results.

### Phase 4 — Detailed Investigation

Once the bleeding has stopped and error rates are recovering, shift to root cause analysis.

**Steps:**

1. **Collect detailed evidence**
   - Full stack traces from error logs
   - Distributed traces for failed requests
   - GPU memory utilization timeline
   - Kernel logs (dmesg) for hardware errors
   - Container runtime logs for OOM decisions

2. **Build incident timeline**
   - First anomaly signal (metric or log)
   - Alert fired time
   - Human response time
   - Mitigation actions and their effect
   - Recovery confirmation time

3. **Identify root cause**
   - Distinguish proximate cause from root cause
   - Example: proximate = OOM, root = KV cache config not adjusted for new model
   - Trace back to the originating change or failure

4. **Assess blast radius**
   - Were other services affected?
   - Was data lost or corrupted?
   - Are there lingering effects (stale caches, broken connections)?

**Phase 4 output:** Root cause analysis document with timeline and evidence.

### Phase 5 — Communication and Escalation

**Stakeholder communication template:**
```
INCIDENT UPDATE — [SEV level] — [Endpoint/Service name]
Status: [Investigating | Mitigating | Monitoring | Resolved]
Impact: [Brief description of customer impact]
Start time: [UTC timestamp]
Current state: [What is happening now]
Next update: [When the next update will be provided]
Actions taken: [Brief list]
```

**Escalation determination:**
- Escalate to on-call infrastructure if hardware (GPU, network, node) suspected
- Escalate to ML team if model-specific behavior (output quality, shape issues)
- Escalate to platform team if orchestration issues (scheduler, autoscaler)
- Escalate to security if traffic pattern suggests abuse or attack

**Incident documentation:**
- Create incident ticket with timeline, actions, and root cause
- Tag with attribution category for trend analysis
- Note what worked and what was slow in the response
- Identify action items for preventing recurrence

**Phase 5 output:** Communication sent, escalation decisions documented, incident ticket created.

## Output Format

```
# Incident Triage Report

## Impact Assessment
- **Severity:** SEV1 / SEV2 / SEV3 / SEV4
- **Scope:** [Single endpoint / Cluster / Global]
- **Customer impact:** [Error rate %, affected users/services]
- **SLO status:** [Within budget / Burning / Breached since HH:MM UTC]

## Attribution
- **Category:** [Model change / Infrastructure / Traffic / Dependency]
- **Evidence:**
  - [Timestamp] [Observation]
  - [Timestamp] [Observation]
- **Confidence:** [High / Medium / Low]

## Immediate Actions (prioritized)
1. [Action] — [Status: Done/In Progress/Blocked] — [Result]
2. [Action] — [Status] — [Result]
3. [Action] — [Status] — [Result]

## Investigation Checklist
- [ ] Full error logs collected
- [ ] Distributed traces captured
- [ ] GPU/hardware health verified
- [ ] Dependency health confirmed
- [ ] Timeline documented
- [ ] Root cause identified

## Communication
[Stakeholder update using template above]

## Escalation
- **Escalated to:** [Team / Nobody]
- **Reason:** [Why escalation was or was not needed]

## Follow-up Actions
- [ ] [Action item for prevention]
- [ ] [Action item for detection improvement]
- [ ] [Postmortem scheduled: Y/N]
```

## Examples

### Example: vLLM Endpoint Returning 503s After Model Update

**Context:** A vLLM endpoint serving a 70B model begins returning HTTP 503 errors 20 minutes after a model weight update was deployed. Error rate jumps from 0.1% to 35%.

#### Phase 1 — Impact Assessment

- **Severity:** SEV2
- **Scope:** Single model endpoint (`llm-70b-v2`), one cluster (us-east-1)
- **Customer impact:** 35% of requests failing with 503, approximately 2,400 users affected
- **SLO status:** 99.9% availability SLO — error budget for the month burned through in 40 minutes. SLO breached.

#### Phase 2 — Quick Attribution

Checking recent changes first:
- **14:00 UTC** — Model weight update deployed (`v2.1.0 -> v2.2.0`). New weights are 2GB larger due to expanded vocabulary embedding.
- **14:18 UTC** — First 503 errors appear in logs.
- **14:20 UTC** — Error rate crosses 5% threshold, alert fires.

Correlation is strong: errors began after deployment. Checking logs:

```
[vllm] ERROR: CUDA out of memory. Tried to allocate 2048 MiB for KV cache.
[vllm] ERROR: Cannot allocate KV cache blocks. Available GPU memory: 1.2 GiB, Required: 3.4 GiB
[vllm] Worker process killed (OOMKilled)
[k8s] Pod llm-70b-v2-serving-7a3b2 restarted (OOMKilled), count: 3
```

Root observation: The new model's larger embedding table consumes more GPU memory at load time, leaving less room for KV cache. Replicas on nodes with less available GPU memory (due to CUDA context fragmentation from previous model loads) cannot allocate sufficient KV cache and crash.

- **Attribution:** Model change
- **Confidence:** High

#### Phase 3 — Immediate Mitigation

1. **Rollback to v2.1.0** — Initiated at 14:25 UTC. Rolling update started. Note: 70B model takes ~8 minutes to load per replica.
2. **Scale up healthy replicas** — Increased replica count from 6 to 10 to handle load with fewer healthy pods during rollback. Healthy pods running v2.1.0 absorb traffic.
3. **Monitor recovery** — By 14:35 UTC, first rollback replicas are ready. Error rate drops to 12%. By 14:45 UTC, all replicas on v2.1.0, error rate back to 0.1%.

#### Phase 4 — Detailed Investigation

**Root cause:** The v2.2.0 model has an expanded vocabulary embedding layer (+2GB). The `gpu_memory_utilization` parameter in vLLM was set to 0.92, which left a thin margin. On nodes where CUDA context fragmentation reduced available contiguous memory, the KV cache allocation failed.

**Why only some replicas?** GPU memory fragmentation varies by node. Nodes that had served multiple model versions accumulated fragmented CUDA contexts. 4 of 6 replicas were on fragmented nodes.

**Timeline:**
| Time (UTC) | Event |
|---|---|
| 14:00 | Model v2.2.0 deployment started |
| 14:08 | First replica finishes loading v2.2.0 |
| 14:12 | 4 of 6 replicas updated, 2 still loading |
| 14:18 | OOMKilled events begin on fragmented nodes |
| 14:20 | Alert fires (5% error rate threshold) |
| 14:23 | On-call acknowledges, begins triage |
| 14:25 | Rollback initiated |
| 14:35 | First rollback replicas ready |
| 14:45 | Full recovery confirmed |

#### Phase 5 — Communication

```
INCIDENT UPDATE — SEV2 — llm-70b-v2 endpoint
Status: Resolved
Impact: 35% error rate for 27 minutes, ~2,400 users affected
Start time: 14:18 UTC
Resolution: Rolled back to model v2.1.0 at 14:25 UTC, full recovery at 14:45 UTC
Root cause: New model version exceeded GPU memory on fragmented nodes
Next steps: Adjust KV cache config, add pre-deployment memory validation
```

**Long-term fixes:**
1. Reduce `gpu_memory_utilization` to 0.85 for this model class to provide margin
2. Add pre-deployment validation that checks model memory footprint against cluster GPU profiles
3. Implement node GPU memory defragmentation during maintenance windows
4. Add canary deployment step that validates memory allocation before full rollout

## Key Principles

- **Mitigate first, investigate second.** A rollback that stops errors in 10 minutes beats a root cause analysis that takes 30 minutes while errors continue. You can always investigate after recovery.

- **SLO burn rate determines urgency, not alert count.** A single alert burning through monthly error budget in an hour is more urgent than 50 alerts that represent normal noise. Calculate burn rate immediately.

- **Recent changes are the most likely culprits.** Always ask: "what changed in the last 4 hours?" Check deployments, config changes, traffic shifts, and infrastructure updates in that order.

- **Communicate early and often.** Send the first stakeholder update within 10 minutes of starting triage, even if it just says "investigating." Silence during an incident erodes trust faster than bad news.

- **Preserve evidence before mitigating.** Capture logs, metrics snapshots, and pod descriptions before rollback or restart destroys the evidence. A 30-second `kubectl describe` saves hours in postmortem.

- **Assume correlated failures are related.** If two things break at the same time, they almost certainly share a cause. Do not treat them as independent incidents until proven otherwise.

- **Know your rollback time.** Large model loading (70B+) takes 5-15 minutes per replica. Factor this into mitigation planning. Sometimes scaling healthy replicas is faster than rolling back.

## Domain Knowledge

### Serving Frameworks
- **vLLM** — PagedAttention for KV cache, continuous batching, tensor parallelism. Common issue: `gpu_memory_utilization` set too high leaves no margin for model size changes.
- **TGI (Text Generation Inference)** — Rust-based, flash attention, quantization support. Watch for: `max_batch_prefill_tokens` causing OOM on long-prompt bursts.
- **Triton Inference Server** — Multi-framework, model ensemble support. Watch for: model repository sync failures, ensemble pipeline partial failures.
- **TensorRT-LLM** — Optimized for NVIDIA GPUs, requires engine compilation. Watch for: engine-model mismatch after update, long engine build times blocking rollout.
- **Ray Serve** — Python-native, autoscaling, multi-model. Watch for: GIL contention, actor failures cascading, head node memory pressure.

### Memory and OOM Patterns
- **KV cache is the primary source of inference OOM.** It is dynamically allocated per request and grows with sequence length. A burst of long-context requests can exhaust GPU memory even if model loading succeeded.
- **CUDA context fragmentation** — Repeated model loading/unloading fragments GPU memory. Available memory may be high but not contiguous enough for large allocations.
- **Host memory OOM** — Tokenization, request queuing, and response assembly happen on CPU. High concurrency can exhaust host memory independently of GPU.

### Request Queue and Batching
- **Queue depth is a leading indicator.** If request queue depth grows unbounded, latency spikes will precede error spikes. Monitor queue depth as an early warning.
- **Continuous batching** adds new requests to a running batch, which increases memory pressure mid-inference. A batch that fit in memory at start may OOM as new requests join.
- **Prefill vs decode** — Prefill (processing the prompt) is compute-bound and memory-intensive. A burst of long prompts can saturate both compute and memory simultaneously.

### Deployment and Rollback
- **Model loading time for large models:** 7B (~1-2 min), 13B (~2-4 min), 70B (~5-15 min). Plan rollback windows accordingly.
- **Rolling updates** can cause transient capacity reduction. If old pods are terminated before new ones are ready, request failures spike. Use `maxUnavailable: 0` for serving workloads.
- **Canary deployments** should validate memory allocation and first-request latency before proceeding. A successful health check does not mean the model can serve at full load.

### Graceful Degradation Strategies
- **Shorter max output tokens** — Reduces KV cache pressure per request, allows more concurrent requests.
- **Lower batch size limits** — Caps memory usage at the cost of throughput.
- **Fallback to smaller model** — Route to a smaller model (e.g., 7B instead of 70B) during outage. Worse quality but maintains availability.
- **Request priority queues** — Serve high-priority customers first, shed low-priority traffic.

### Health Check Patterns
- **Liveness probe:** Process is alive and responsive. Failure = restart the pod.
- **Readiness probe:** Model is loaded and can accept requests. Failure = remove from load balancer.
- **Startup probe:** Model is still loading. Prevents liveness probe from killing slow-starting large model pods.
- Misconfigured probes are a common incident cause. A readiness probe that always returns healthy will route traffic to pods that cannot serve.

### Common Incident Patterns
| Pattern | Signal | Typical cause |
|---|---|---|
| OOM after model update | OOMKilled events, restart loops | New model larger than allocated memory or KV cache config |
| Latency spike after traffic surge | P99 up, queue depth growing | Insufficient replicas, autoscaler too slow |
| 503 after node drain | Pods evicted, not rescheduled | Insufficient capacity on remaining nodes, GPU resource fragmentation |
| Timeout after dependency outage | Upstream timeout in logs | Tokenizer, feature store, or registry unreachable |
| Crash during long generation | OOM mid-request, partial responses | KV cache grew beyond limit during long output sequence |
| Startup failure after image update | CrashLoopBackOff, import errors | Python dependency conflict, CUDA version mismatch |

## Related Skills

- Use `latency-regression-analyzer` when latency worsens without acute error-rate or availability impact.
- Use `autoscaling-reviewer` when the incident is caused by scaling lag, cold start, flapping, or replica policy.
- Use `node-health-triage` when serving failures correlate with GPU Xid/ECC, node NotReady, thermal throttling, or hardware alerts.
- Use `oom-rootcause-analyzer` when the primary evidence is model, KV cache, CPU, or host memory OOM.
- Use `ai-infra-oncall-copilot` when multiple alerts fire and the first task is severity, ownership, and communication.

## Common Mistakes

- Continuing root-cause analysis while customer impact is active and no mitigation is underway.
- Rolling back or restarting without preserving logs, pod descriptions, metrics snapshots, and deployment history.
- Treating health-check success as proof the model can serve real traffic.
- Ignoring request shape changes such as long prompts, output-token growth, or new clients.
- Assuming a 503 is always application code rather than capacity, model loading, dependency, or node health.
- Omitting confidence and evidence from attribution during a high-pressure incident.

## Quality Checklist

- [ ] Severity, scope, customer impact, SLO status, and burn rate are stated up front.
- [ ] Mitigation actions are prioritized before deep investigation when impact is ongoing.
- [ ] Attribution includes category, evidence, timestamps, and confidence.
- [ ] Communication draft includes status, impact, next update, and owner.
- [ ] Escalation path is explicit and tied to evidence or time-box criteria.
- [ ] Follow-up items target prevention, detection, and rollback/readiness gaps.
