---
name: autoscaling-reviewer
description: Use when inference autoscaling policies cause over-provisioning, under-provisioning, cold starts, flapping, or pre-launch risk.
---

# Autoscaling Policy Reviewer

## Overview

Reviews autoscaling configurations for inference serving deployments. Identifies
misconfigured scaling policies, cold start bottlenecks, and cost/performance
tradeoffs. Produces actionable recommendations with specific parameter changes,
cost impact estimates, and before/after comparisons.

Autoscaling for GPU inference workloads is fundamentally different from
traditional web service scaling. Model loading times dominate cold start (a 70B
parameter model takes 5-15 minutes on A100), GPU memory utilization is static
after load and useless as a scaling signal, and the cost of a single idle GPU
instance dwarfs dozens of idle CPU pods. Getting the policy wrong in either
direction is expensive — over-provisioning wastes GPU-hours at $2-30/hr per
instance, while under-provisioning causes latency SLA violations and request
failures during scale-up windows.

## When to Use

Use this skill when you observe or suspect any of the following:

- **Over-provisioned infrastructure** — idle GPUs, low request-per-replica ratios,
  utilization consistently below 30%
- **Under-provisioned during scale events** — latency spikes correlating with
  traffic ramps, 429/503 errors during peak transitions
- **Cold start SLA violations** — time from scale decision to first served request
  exceeds acceptable bounds
- **Scaling oscillation (flapping)** — replicas repeatedly scaling up and down in
  short cycles, causing churn and instability
- **Pre-launch policy evaluation** — reviewing a proposed autoscaling config before
  deploying to production
- **Scaling system migration** — moving from HPA to KEDA, from reactive to
  predictive scaling, or changing cloud providers

**Do NOT use for:**
- Active serving incidents — use `serving-incident-triage` instead
- General latency investigation unrelated to scaling — use `latency-regression-analyzer`
- Cluster-level resource planning — use `gpu-capacity-planner`
- Model optimization to reduce resource needs — use model optimization tooling outside this skill library

## Inputs

Gather these before starting the review. Not all are strictly required, but
incomplete inputs produce weaker recommendations.

### 1. QPS Patterns
- Time series of requests per second over at least 7 days
- Identify diurnal patterns (day/night), weekly patterns (weekday/weekend)
- Peak-to-trough ratio (e.g., 10:1 means 10x traffic at peak vs. off-peak)
- Burst characteristics — how fast does traffic ramp? (requests/sec/min)

### 2. Instance Count Timeline
- Actual replica count over the same time window as QPS
- Overlay with QPS to visualize scaling lag
- Note any manual scaling interventions

### 3. Cold Start Metrics
- Total time from scale decision to first request served
- Breakdown: scheduling latency + image pull + model load + warmup
- Variation across instance types and availability zones

### 4. Scaling Policies (Configuration)
- HPA, VPA, KEDA, or custom controller YAML/config
- Trigger metrics, thresholds, cooldown periods
- Min/max replica bounds
- Any scheduled scaling rules

### 5. Cost Per Instance
- GPU type (A100, H100, L4, T4, etc.)
- Pricing model: on-demand, spot, reserved
- Cost per hour per instance
- Any committed use discounts

### 6. SLA Requirements
- Maximum P99 latency target
- Maximum error rate during scaling events
- Maximum cold start time (if defined)
- Availability target (e.g., 99.9%)

## The Process (Phased Workflow)

### Phase 1 — Current State Analysis

Map the relationship between traffic and provisioned capacity.

**Steps:**

1. **Plot QPS against instance count** over the review window. Look for:
   - Instances where replicas lag behind QPS increases (under-provisioning windows)
   - Instances where replicas remain high after QPS drops (over-provisioning windows)
   - Correlation tightness — does instance count track QPS shape?

2. **Calculate actual utilization per replica:**
   ```
   effective_utilization = actual_qps / (num_replicas * max_qps_per_replica)
   ```
   Flag periods where utilization drops below 30% (over-provisioned) or exceeds
   85% (under-provisioned, likely causing latency degradation).

3. **Identify over-provisioning periods:**
   - Duration and frequency of <30% utilization windows
   - Excess replica count during those windows
   - Calculate waste: `excess_replicas * hours * cost_per_hour`

4. **Identify under-provisioning periods:**
   - Duration and frequency of latency spikes correlated with traffic ramps
   - Error rates (429, 503, timeouts) during these windows
   - Estimate revenue/SLA impact if available

5. **Summarize current state:**
   ```
   Metric                    Value
   ─────────────────────────────────
   Avg utilization           XX%
   Peak utilization          XX%
   Trough utilization        XX%
   Over-provisioned hours    XX hrs/week
   Under-provisioned hours   XX hrs/week
   Estimated waste cost      $XX/week
   SLA violations            XX events/week
   ```

### Phase 2 — Scaling Behavior Review

Examine the scaling policy mechanics and identify mismatches with the workload.

**Steps:**

1. **Identify the trigger metric:**
   - CPU utilization — appropriate for CPU-bound services, NOT for GPU inference
   - GPU utilization — misleading; GPU compute util fluctuates but GPU memory is
     static after model load
   - QPS or inflight requests — usually the correct metric for inference
   - Queue depth — good for batch/async inference
   - Custom composite metric — review formula for correctness

2. **Evaluate the trigger metric against the workload:**
   - Does the metric actually correlate with capacity exhaustion?
   - Common mistake: HPA on CPU for GPU inference — CPU may sit at 40% while GPU
     is saturated at 95%, so scaling never triggers until it is far too late
   - Check: plot the trigger metric against actual latency P99. If latency spikes
     while the trigger metric is below threshold, the metric is wrong.

3. **Review scale-up behavior:**
   - Scale-up threshold and the delay before action
   - Number of replicas added per step (1? percentage-based? all-at-once?)
   - Does scale-up speed match traffic ramp rate?
   - Calculate: time from traffic increase to new replica serving = 
     `detection_delay + decision_delay + cold_start_time`

4. **Review scale-down behavior:**
   - Scale-down threshold and cooldown period
   - `stabilizationWindowSeconds` — is it long enough to prevent flapping?
   - Typical safe value: 300-600s for GPU workloads (longer than CPU workloads
     because the cost of a false scale-down is a full cold start cycle)

5. **Check for oscillation:**
   - Look for patterns: scale-up → scale-down → scale-up within 10-minute windows
   - Each oscillation cycle costs one full cold start — quantify the waste
   - Root causes: cooldown too short, threshold too close to steady-state,
     stabilization window too narrow

6. **Review replica bounds:**
   - `minReplicas`: should cover baseline (trough) traffic without scaling
   - `maxReplicas`: should handle peak + safety margin
   - If `minReplicas` is 0 or 1 for a latency-sensitive service, flag it

### Phase 3 — Cold Start Analysis

Cold start is the hidden cost of autoscaling. Every scale-up event pays this tax.

**Steps:**

1. **Decompose cold start time:**
   ```
   Total cold start = scheduling + image_pull + model_load + warmup
   ```
   Typical breakdown for GPU inference:
   | Component     | Typical Range      | Notes                              |
   |---------------|--------------------|------------------------------------|
   | Scheduling    | 5-30s              | Depends on cluster headroom        |
   | Image pull    | 30s-5min           | Image size, registry proximity     |
   | Model load    | 1-15min            | Model size, storage type           |
   | Warmup        | 10-60s             | JIT compilation, CUDA init         |

2. **Identify the dominant component:**
   - For most GPU inference: model loading dominates
   - 70B parameter model on A100: 5-15 minutes from disk
   - With NVMe caching: seconds instead of minutes
   - With pre-pulled images: eliminates 2-5 minutes

3. **Evaluate pre-warming strategies currently in use (or missing):**
   - **Min replicas** — keeps baseline warm, simplest approach
   - **Proactive scaling** — scale before traffic arrives (predictive)
   - **Model caching on local NVMe** — dramatically reduces load time
   - **Image pre-pulling (DaemonSet)** — eliminates image pull from critical path
   - **Warm pool / standby replicas** — pre-loaded but not serving

4. **Calculate cold start impact on SLA:**
   ```
   If SLA = P99 < 500ms
   And cold start = 8 minutes
   Then every scale-up event causes 8 minutes of SLA violation
   for requests routed to the new replica (or queued waiting for it)
   ```

5. **Assess scale-to-zero feasibility:**
   - Cost savings from scale-to-zero: `min_replica_cost * idle_hours`
   - Cold start penalty: full cold start on first request
   - Decision: only viable for non-latency-sensitive workloads (batch, async)
   - For latency-sensitive: maintain min replicas, never scale to zero

### Phase 4 — Policy Recommendations

Synthesize findings into specific, actionable changes.

**Steps:**

1. **Generate parameter-level recommendations:**
   Each recommendation must include:
   - The specific parameter to change
   - Current value
   - Proposed value
   - Rationale (tied to a finding from Phases 1-3)
   - Expected impact (quantified where possible)

2. **Evaluate scaling metric changes:**
   If the trigger metric is wrong (Phase 2), propose a replacement:
   - For GPU inference: QPS-based or inflight-request-based via KEDA
   - Provide example KEDA ScaledObject or HPA config with custom metrics

3. **Evaluate predictive scaling:**
   If traffic has strong diurnal/weekly patterns (Phase 1):
   - Propose scheduled scaling rules for known patterns
   - Pre-warm before predicted ramps (e.g., 30 min before morning peak)
   - Keep reactive scaling as a safety net for unexpected spikes

4. **Cost/performance tradeoff summary:**
   ```
   Scenario              Monthly Cost    P99 Latency    SLA Violations
   ──────────────────────────────────────────────────────────────────────
   Current policy        $XX,XXX         XXms           XX/month
   Proposed (balanced)   $XX,XXX         XXms           XX/month
   Proposed (cost-opt)   $XX,XXX         XXms           XX/month
   Proposed (perf-opt)   $XX,XXX         XXms           XX/month
   ```

5. **Produce the final recommendation set**, prioritized by impact.

6. **Assign confidence to each recommendation:**
   - HIGH when QPS, replica count, latency, cold start, and policy timelines all align.
   - MEDIUM when the mechanism is plausible but one major input is missing.
   - LOW when the recommendation depends on unverified assumptions; list what data would raise confidence.

## Output Format

```markdown
# Autoscaling Policy Review: [Service Name]

## Executive Summary
[2-3 sentences: primary issue, estimated cost impact, recommended action]

## Current State
| Metric                  | Value          |
|-------------------------|----------------|
| Avg utilization         | XX%            |
| Over-provisioned hours  | XX hrs/week    |
| Under-provisioned hours | XX hrs/week    |
| Weekly waste cost       | $X,XXX         |
| Weekly SLA violations   | XX events      |

## Issues Identified
| # | Issue                        | Severity | Evidence                     |
|---|------------------------------|----------|------------------------------|
| 1 | Wrong scaling metric (CPU)   | High     | GPU at 95% when CPU at 40%   |
| 2 | Cold start exceeds SLA       | High     | 8min cold start vs 500ms SLA |
| 3 | Aggressive scale-down        | Medium   | Flapping 12x/day             |

## Recommended Changes
| Parameter                    | Current       | Proposed      | Rationale                     | Expected Impact         |
|------------------------------|---------------|---------------|-------------------------------|-------------------------|
| Scaling metric               | CPU util      | QPS (KEDA)    | CPU does not reflect GPU load | Eliminates false-calm   |
| scaleTargetRef metric        | cpu 80%       | qps 70/replica| Match actual capacity signal  | Scales 3-5 min earlier  |
| stabilizationWindowSeconds   | 60s           | 300s          | Prevent flapping              | -12 flap events/day     |
| minReplicas                  | 1             | 3             | Cover baseline traffic        | No cold start for base  |

## Confidence and Data Gaps
- **Overall confidence:** HIGH / MEDIUM / LOW
- **Missing inputs:** [metrics or configs that would change the conclusion]
- **Assumptions:** [capacity, cold start, cost, or SLA assumptions]

## Proposed Configuration
[Specific YAML for the recommended policy — HPA, KEDA ScaledObject, etc.]

## Cost/Performance Tradeoff
| Scenario         | Monthly Cost | P99 Latency | SLA Violations/mo |
|------------------|-------------|-------------|-------------------|
| Current          | $X,XXX      | XXms        | XX                |
| Proposed         | $X,XXX      | XXms        | XX                |

## Cold Start Mitigation
[Specific recommendations for reducing cold start impact]
```

## Examples

### Example: HPA on CPU for GPU Inference Service

**Situation:** An LLM inference service running on A100 GPUs uses Kubernetes HPA
with CPU utilization as the scaling trigger. The team reports intermittent latency
spikes during afternoon traffic peaks despite "normal" HPA metrics.

**Phase 1 — Current State Analysis:**
```
QPS peak: 150 req/s (2pm-4pm), trough: 15 req/s (3am-5am)
Peak/trough ratio: 10:1
Replicas during peak: 4 (max configured: 8)
GPU utilization at peak: 92-98%
CPU utilization at peak: 38-42%
HPA never scales beyond 4 replicas because CPU target (80%) is never reached
Avg utilization: 45% (dragged down by overnight over-provisioning at minReplicas=3)
```

**Phase 2 — Scaling Behavior Review:**
```yaml
# Current HPA config
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
spec:
  minReplicas: 3
  maxReplicas: 8
  metrics:
  - type: Resource
    resource:
      name: cpu
      target:
        type: Utilization
        averageUtilization: 80
  behavior:
    scaleDown:
      stabilizationWindowSeconds: 60
```

Finding: HPA targets CPU at 80%, but GPU inference saturates GPU compute at ~70%
CPU utilization. The HPA trigger will never fire during normal GPU saturation.
The 60s scale-down stabilization is dangerously short for GPU workloads.

**Phase 3 — Cold Start Analysis:**
```
Image pull:   3 min 20s  (25GB image, no pre-pull)
Model load:   7 min 45s  (70B model from S3)
Warmup:       25s        (CUDA context + JIT)
Total:        11 min 30s
```

Even if scaling triggered correctly, an 11.5-minute cold start means the traffic
spike is already subsiding by the time new replicas are serving.

**Phase 4 — Recommendations:**

Switch from HPA/CPU to KEDA with Prometheus QPS metric:

```yaml
apiVersion: keda.sh/v1alpha1
kind: ScaledObject
metadata:
  name: llm-inference-scaler
spec:
  scaleTargetRef:
    name: llm-inference
  minReplicaCount: 3
  maxReplicaCount: 10
  cooldownPeriod: 300
  triggers:
  - type: prometheus
    metadata:
      serverAddress: http://prometheus:9090
      metricName: http_requests_per_second
      query: |
        sum(rate(http_requests_total{service="llm-inference"}[2m]))
      threshold: "35"  # 35 QPS per replica target (70% of 50 max)
```

Additional recommendations:
- Deploy DaemonSet image pre-puller: saves ~3 minutes per cold start
- Add NVMe model cache: reduces model load from 7:45 to ~30 seconds
- Set `minReplicaCount: 4` to cover afternoon baseline without scaling
- Add scheduled scaling: pre-warm to 6 replicas at 1:30pm before daily peak

**Expected outcome:**
```
                  Current      Proposed
Monthly cost      $8,700       $9,200 (+6%)
Latency spikes    18/month     1-2/month (-89%)
Cold start time   11m 30s      55s (with NVMe cache)
SLA violations    18/month     0-2/month
```

The 6% cost increase eliminates nearly all SLA violations. The marginal cost of
one additional baseline replica ($500/mo) is far less than the engineering time
spent investigating latency spikes.

## Key Principles

1. **The right scaling metric depends on the workload.** GPU inference should
   almost never scale on CPU utilization. Use QPS, inflight requests, or queue
   depth — metrics that directly reflect demand on the bottleneck resource.

2. **Cold start is the hidden cost of autoscaling.** A policy that looks optimal
   on paper (tight scaling, low waste) may be unacceptable if every scale-up
   event incurs a 10-minute cold start. Factor cold start into every policy
   decision.

3. **Scale-down must be conservative.** Flapping (rapid scale-up/scale-down
   cycles) wastes more money and causes more disruption than slight
   over-provisioning. Use stabilization windows of 300-600s for GPU workloads.

4. **Min replicas should cover baseline traffic.** For latency-sensitive services,
   do not scale to zero. The min replica count should handle trough traffic
   without any scaling events.

5. **Quantify both sides of the tradeoff.** Every recommendation must include
   both the cost impact and the performance impact. "Switch to metric X" is
   incomplete without "$Y/month more, Z fewer SLA violations."

6. **Predictive beats reactive for known patterns.** If traffic has a consistent
   diurnal shape, use scheduled scaling to pre-warm before the ramp. Reactive
   scaling is the safety net, not the primary mechanism.

7. **Validate with the trigger metric test.** Plot your trigger metric against
   actual latency P99. If latency spikes while the trigger metric is below
   threshold, the metric is wrong. This is the single most common autoscaling
   misconfiguration.

## Domain Knowledge

### GPU Inference Cold Start Characteristics
- **Model loading dominates cold start time.** A 70B parameter model takes 5-15
  minutes to load from object storage to GPU memory on A100. This is the primary
  bottleneck, not image pull or scheduling.
- **Pre-pulling images** via DaemonSet reduces startup by 2-5 minutes by
  eliminating the image pull from the critical path.
- **Model caching on local NVMe** transforms cold start from minutes to seconds.
  The model is pre-loaded to fast local storage; loading to GPU is bounded by
  PCIe bandwidth rather than network throughput.
- **Scale-to-zero** is cost-efficient for batch/async workloads but causes severe
  cold start for latency-sensitive services. Only use when the cost of idle GPUs
  exceeds the cost of occasional cold starts.

### Scaling Systems
- **HPA (Horizontal Pod Autoscaler):** Built into Kubernetes. Supports CPU,
  memory, and custom metrics. Limited to Kubernetes metrics API.
- **VPA (Vertical Pod Autoscaler):** Adjusts resource requests/limits. Not
  suitable for GPU inference (cannot dynamically change GPU allocation).
- **KEDA:** Supports Prometheus metrics, HTTP request count, queue depth (SQS,
  Kafka, RabbitMQ), cron schedules, and custom scalers. Preferred for inference
  workloads due to flexible metric support.
- **Custom controllers:** Sometimes necessary for complex scaling logic (e.g.,
  scaling based on model-specific token generation rate).

### Scaling Parameters Reference
- **`stabilizationWindowSeconds`**: The window over which the autoscaler considers
  the highest (scale-down) or lowest (scale-up) recommendation. Typical: 300s
  for scale-down on GPU workloads. Prevents flapping.
- **Target utilization should account for variance.** A 70% target with high
  traffic variance means occasional spikes above capacity. If variance is high,
  lower the target or increase min replicas.
- **GPU memory utilization is NOT a good scaling metric.** GPU memory is allocated
  statically when the model loads. It does not change with request volume. Use
  GPU compute utilization, QPS, or inflight requests instead.

### Metric Selection Guide
| Workload Type           | Recommended Metric         | Why                                    |
|-------------------------|----------------------------|----------------------------------------|
| Real-time inference     | QPS per replica            | Directly measures demand               |
| Streaming inference     | Inflight requests          | Captures long-running connections      |
| Batch inference         | Queue depth                | Matches pending work                   |
| Mixed CPU+GPU pipeline  | Custom composite           | Weight GPU and CPU signals             |

### Predictive Autoscaling
- Traffic with strong diurnal patterns (>3:1 peak/trough ratio with consistent
  timing) benefits from time-based scheduled scaling.
- Pre-warm 15-30 minutes before the predicted ramp, accounting for cold start.
- Use historical QPS data (7-30 day rolling window) to set scheduled targets.
- Always maintain reactive scaling as a fallback for unexpected spikes.
- KEDA `cron` trigger can be combined with metric-based triggers for hybrid
  scheduled + reactive scaling.

### Cost Estimation Shortcuts
- A100 80GB on-demand: ~$3-4/hr (cloud-dependent)
- H100 80GB on-demand: ~$8-12/hr (cloud-dependent)
- L4 24GB on-demand: ~$0.70-1.00/hr
- T4 16GB on-demand: ~$0.35-0.50/hr
- Spot pricing: typically 60-70% discount but with interruption risk
- Reserved (1yr): typically 30-40% discount
- One idle A100 instance for 12 hours/day = ~$1,300/month waste

## Related Skills

- Use `serving-incident-triage` when autoscaling problems are actively causing customer impact or an outage.
- Use `latency-regression-analyzer` when the primary symptom is P95/P99 latency regression and scaling is only one suspect.
- Use `gpu-capacity-planner` when policy tuning cannot solve sustained cluster-level GPU shortage.
- Use `gpu-cost-attributor` when the review is primarily about spend, waste, chargeback, or budget reporting.
- Use `oom-rootcause-analyzer` when replica crashes or scale failures are driven by model or KV cache memory pressure.

## Common Mistakes

- Scaling GPU inference on CPU utilization without proving CPU tracks capacity exhaustion.
- Ignoring cold start and recommending aggressive scale-down for latency-sensitive services.
- Treating GPU memory utilization as demand signal even though it is mostly static after model load.
- Optimizing cost without quantifying latency, error-rate, and SLO risk.
- Forgetting that large model rollback and scale-up can take minutes, not seconds.
- Recommending new thresholds without evidence from QPS, queue depth, replica count, and latency timelines.

## Quality Checklist

- [ ] Current state quantifies utilization, over-provisioned hours, under-provisioned windows, waste cost, and SLA events.
- [ ] Trigger metric is validated against actual P99 latency and capacity saturation evidence.
- [ ] Cold start is decomposed into scheduling, image pull, model load, and warmup.
- [ ] Recommendations include exact parameters, current/proposed values, rationale, expected impact, and risk.
- [ ] Cost/performance tradeoff compares current, balanced, cost-optimized, and performance-optimized options when relevant.
- [ ] Confidence and data gaps are explicit for every major recommendation.
