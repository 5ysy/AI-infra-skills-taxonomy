---
name: latency-regression-analyzer
description: Use when inference serving latency increases, P95/P99 regress, TTFT/TPOT changes, or SLA latency budget is at risk.
---

# Latency Regression Analyzer

## Overview

Investigates gradual or sudden latency regressions in inference serving systems. Correlates
latency changes with deployment history, traffic patterns, and resource utilization to identify
the regression source. Produces a structured suspect ranking with mechanistic explanations and
a fix-vs-rollback recommendation.

This skill operates on the principle that latency regressions always have a cause — the job is
to narrow candidates systematically rather than guessing. The shape of the regression (which
percentiles moved, gradual vs. sudden, consistent vs. intermittent) eliminates entire categories
of root cause before any deep investigation begins.

## When to Use

Use this skill when:

- P95 or P99 latency is trending upward over hours or days
- A sudden latency jump correlates with a recent deployment or config change
- SLA budget is approaching violation (e.g., P99 < 500ms SLA and current P99 is 420ms rising)
- An A/B test shows a statistically significant latency difference between variants
- Users or downstream services report increased response times from inference endpoints
- Latency has increased but error rates remain stable (the system works, just slower)

Do NOT use this skill for:

- Acute outages with elevated error rates — use `serving-incident-triage` instead
- Autoscaling configuration tuning without a regression trigger — use `autoscaling-reviewer`
- Throughput optimization without a latency regression — use `distributed-training-profiler` for training or serving performance tooling outside this library
- Initial capacity planning — use `gpu-capacity-planner`

## Inputs

Gather as many of the following as available before starting analysis. Items 1-3 are required;
4-6 significantly improve root-cause confidence.

### 1. Latency Time Series (Required)

- P50, P95, P99 over the affected period and a known-good baseline period
- Ideally broken down by TTFT (Time to First Token) and TPOT (Time Per Output Token)
- Histogram or heatmap preferred over simple averages
- Minimum granularity: 1-minute buckets for sudden regressions, 15-minute for gradual

### 2. Deployment Changelog (Required)

- Model version changes (architecture, size, quantization)
- Serving framework updates (vLLM, TGI, Triton version changes)
- Configuration changes (batch size, max concurrent requests, timeout, KV cache settings)
- Infrastructure changes (GPU type, node count, network topology)
- Timestamps for every change, correlated to the same clock as latency metrics

### 3. Traffic Characteristics (Required)

- QPS (queries per second) over the same time window as latency data
- Request size distribution — input token count histogram
- Output token count distribution
- Concurrent user / connection count
- Any known traffic pattern changes (new client, batch job, crawler)

### 4. Resource Utilization (Recommended)

- GPU utilization (compute %) and GPU memory usage per replica
- CPU utilization and system memory
- Network I/O (especially for tensor-parallel or pipeline-parallel setups)
- Disk I/O (relevant if model weights are being loaded or swapped)
- GPU temperature (thermal throttling indicator)

### 5. Serving Configuration (Recommended)

- Batch size settings (max batch size, dynamic batching window)
- Max concurrent requests / queue depth limits
- Timeout configuration
- KV cache allocation (max sequence length, pre-allocated blocks)
- Tensor parallelism / pipeline parallelism degree
- Quantization settings (GPTQ, AWQ, INT8, FP8, none)
- Speculative decoding configuration if enabled

### 6. Profiling Data (Optional)

- Per-request latency breakdown: tokenization, prefill, decode, detokenization, post-processing
- Queue wait time vs. compute time
- Batch formation time
- Memory allocation traces
- CUDA kernel profiling (nsight, torch profiler)

## The Process (Phased Workflow)

### Phase 1 — Regression Characterization

Before investigating causes, characterize the regression itself. The shape of the problem
eliminates categories of root cause.

**Step 1.1: Determine onset pattern**

- **Sudden** (step function): Points to a discrete event — deployment, config change, traffic
  spike that exposed a limit. Check deployment changelog for events within the onset window.
- **Gradual** (ramp): Points to a continuous process — growing traffic, memory leak, cache
  fragmentation, model drift causing longer outputs. Look for monotonic trends in traffic or
  resource utilization.

**Step 1.2: Measure magnitude**

- Calculate the absolute and percentage increase for each percentile (P50, P95, P99).
- Compare against SLA thresholds — how much budget remains?
- Determine if the magnitude is constant or growing over time.

**Step 1.3: Identify affected percentiles**

This is the most informative diagnostic signal:

| Pattern | Interpretation |
|---|---|
| P50 shifted up | Systemic change — every request is slower. Model change, reduced compute, global config. |
| P99 shifted, P50 stable | Tail latency / contention — queuing, batch interference, GC pauses, thermal throttle. |
| P95 and P99 shifted, P50 stable | Moderate contention — likely batch size or concurrency related. |
| All percentiles shifted proportionally | Uniform slowdown — compute reduction or model size increase. |
| P99 spikes intermittently | Periodic interference — garbage collection, checkpointing, competing workloads. |

**Step 1.4: Check consistency**

- Is the regression consistent across all replicas or isolated to specific nodes?
- Is it consistent across all request types or specific to certain input lengths / models?
- Is it time-of-day dependent (traffic-correlated)?
- Does it correlate with specific GPU devices (hardware issue)?

**Document the characterization before proceeding. It constrains all subsequent investigation.**

### Phase 2 — Change Correlation

Overlay the latency time series with all known changes to identify temporal candidates.

**Step 2.1: Build a unified timeline**

Create a single timeline containing:

- Latency percentile values (P50, P95, P99)
- Deployment events (model changes, config changes, infra changes)
- Traffic metrics (QPS, request size distribution)
- Resource utilization (GPU util, memory, temperature)

**Step 2.2: Identify temporal candidates**

For each change event, check:

- Did the latency shift begin within the expected propagation time of this change?
- For rolling deployments: does the latency shift correlate with rollout percentage?
- For traffic changes: does the latency shift correlate with the traffic metric?

**Step 2.3: Eliminate non-candidates**

Remove candidates where:

- The timing does not align (change happened after the regression started)
- The change was reverted but latency did not recover
- The change was deployed to a subset of replicas but all replicas show regression

**Step 2.4: Rank remaining candidates by temporal proximity**

Closer temporal correlation = higher initial ranking. But correlation is not causation —
Phase 3 verifies the mechanism.

### Phase 3 — Suspect Analysis

For each candidate from Phase 2, analyze the specific mechanism that would cause the
observed regression. A candidate without a plausible mechanism is not a root cause.

**Category A: Model-level changes**

Analyze if a model change explains the regression:

- **Larger model or different architecture**: More parameters → more memory bandwidth for decode,
  more compute for prefill. Check if TTFT increased (prefill-bound) or TPOT increased
  (decode/memory-bound) or both.
- **Changed quantization**: Moving from INT4 to FP16 increases memory bandwidth requirement.
  Moving from FP16 to INT8 should decrease it — if latency increased, suspect dequantization
  overhead or reduced batch efficiency.
- **Different attention mechanism**: GQA vs. MHA affects KV cache size. Sliding window attention
  vs. full attention affects memory access patterns.
- **Longer default output**: If the model now generates longer responses (e.g., different
  system prompt, different stop criteria), decode latency increases proportionally.

**Category B: Infrastructure-level changes**

- **Batch configuration**: Increased max batch size can increase latency per request due to
  memory contention even while increasing throughput. Decreased batch size can increase queuing.
- **KV cache settings**: Reduced KV cache blocks → more preemptions / swapping. Increased max
  sequence length → fewer concurrent sequences → more queuing.
- **GPU contention**: New co-located workloads, reduced GPU allocation, MIG reconfiguration.
- **Framework update**: New version of vLLM, TGI, or Triton may change scheduling, batching,
  or memory management behavior. Check release notes for relevant changes.
- **Thermal throttling**: Sustained high GPU utilization causes thermal throttling after
  minutes to hours. Typical impact: 10-20% throughput reduction. Check GPU temperature logs.

**Category C: Traffic-level changes**

- **QPS increase beyond capacity**: Once QPS exceeds serving capacity, queue depth grows and
  tail latency increases non-linearly. Check if QPS crossed a threshold near the regression.
- **Input distribution shift**: Longer inputs increase prefill time. If mean input length
  increased, prefill latency increases proportionally. This shifts P50 if the shift is
  systemic.
- **Concurrent request increase**: More concurrent requests compete for GPU memory and compute.
  With continuous batching, this may not show until a threshold is crossed.
- **Request pattern change**: Bursty traffic patterns cause queue spikes that smooth QPS
  averages hide. Check QPS variance, not just mean.

**For each suspect, document:**

1. The suspect (what changed)
2. The proposed mechanism (how it causes the observed regression)
3. The evidence supporting the mechanism
4. The evidence against (or gaps in evidence)
5. Confidence level: HIGH (mechanism verified with data), MEDIUM (mechanism plausible with
   partial data), LOW (temporal correlation only)

### Phase 4 — Recommendation

Based on the suspect analysis, recommend a course of action.

**Step 4.1: Decision framework — Fix vs. Rollback**

| Factor | Favors Fix | Favors Rollback |
|---|---|---|
| Root cause confidence | HIGH — mechanism is understood | LOW — still guessing |
| Fix complexity | Simple config change or scaling | Requires code/model changes |
| Fix time estimate | Minutes to hours | Days or longer |
| Rollback cost | High — quality regression, data loss | Low — previous version is stable |
| SLA margin | Buffer remains | SLA is actively violated |
| Business impact | Latency increase is tolerable short-term | Users/revenue actively impacted |

**Step 4.2: If recommending a fix**

Provide:

- Exact change to make (config value, scaling action, resource allocation)
- Expected impact with reasoning
- Rollback trigger — if the fix does not improve latency by X% within Y minutes, rollback
- Monitoring to watch during and after the fix

**Step 4.3: If recommending a rollback**

Provide:

- What to rollback to (specific version, config, resource allocation)
- Expected recovery time
- Post-rollback investigation plan to understand the root cause
- Requirements before re-attempting the change that caused the regression

**Step 4.4: If recommending "ship the regression"**

Sometimes the latency increase is an acceptable trade-off:

- Model quality improvement justifies the latency cost
- The regression stays within SLA
- Cost of mitigation exceeds business impact of the latency increase

Document the trade-off analysis explicitly so stakeholders can make an informed decision.

**Step 4.5: Verification plan**

Regardless of the recommendation, define:

- Success metric (e.g., "P99 returns below 400ms within 30 minutes")
- Monitoring dashboard or query to watch
- Escalation criteria if the recommendation does not work
- Timeline for re-evaluation

## Output Format

```
## Latency Regression Analysis Report

### 1. Regression Characterization
- **Onset**: [sudden | gradual], first observed [timestamp]
- **Magnitude**: P50 [baseline → current, +X%], P95 [...], P99 [...]
- **Pattern**: [systemic | tail-only | intermittent]
- **Scope**: [all replicas | specific nodes], [all request types | specific]
- **TTFT impact**: [increased | stable] — [prefill-bound | not]
- **TPOT impact**: [increased | stable] — [decode-bound | not]

### 2. Suspect Ranking

| Rank | Suspect | Mechanism | Confidence | Key Evidence |
|------|---------|-----------|------------|--------------|
| 1 | ... | ... | HIGH/MED/LOW | ... |
| 2 | ... | ... | HIGH/MED/LOW | ... |

### 3. Detailed Analysis of Top Suspect
[Mechanism explanation with data]
[Evidence supporting]
[Evidence against or gaps]

### 4. Recommendation
- **Action**: [Fix | Rollback | Ship the regression]
- **Specific steps**: [...]
- **Expected outcome**: [...]
- **Rollback trigger**: [...]
- **Timeline**: [...]

### 5. Verification Plan
- **Success metric**: [...]
- **Monitoring**: [...]
- **Re-evaluation**: [...]
```

## Examples

### Example: P99 Latency +40% After Model Upgrade

**Scenario**: P99 latency increased from 350ms to 490ms after upgrading from Llama-2-70B to
Llama-3-70B on a vLLM serving cluster. P50 increased from 120ms to 140ms (+17%). The upgrade
was deployed at 14:00 UTC; latency increase was observed starting at 14:15 UTC as the rolling
deployment progressed. QPS and request distribution remained stable.

**Phase 1 — Characterization**:

- Onset: Sudden, correlated with rolling deployment (14:00-14:30 UTC)
- Magnitude: P50 +17%, P95 +28%, P99 +40% — tail percentiles affected disproportionately
- Pattern: Consistent across all upgraded replicas, not present on remaining Llama-2 replicas
- TTFT: Increased ~10% — minor prefill impact
- TPOT: Increased ~20% — moderate decode impact
- Key signal: P99 >> P50 increase indicates contention, not just a uniform slowdown

**Phase 2 — Correlation**:

- Llama-2-70B → Llama-3-70B deployment at 14:00 is the primary temporal candidate
- No traffic changes, no infra changes, no config changes in the window
- Latency increase tracks rollout percentage precisely

**Phase 3 — Suspect Analysis**:

Suspect 1 (HIGH confidence): **KV cache memory increase causing reduced effective batch size**

- Llama-3-70B uses GQA but has increased hidden dimension and more layers than Llama-2-70B
- KV cache per sequence per layer increased from ~0.5MB to ~0.7MB
- At max sequence length 4096, total KV cache per sequence: Llama-2 ~32MB, Llama-3 ~45MB
- With 80GB GPU memory, ~24GB available for KV cache after model weights and activations
- Llama-2: ~750 concurrent sequences, Llama-3: ~533 concurrent sequences
- At high QPS, reduced concurrency causes queuing → P99 increases non-linearly
- This explains the disproportionate P99 impact: at low load, batches are small and no
  queuing occurs (P50 impact is just the raw model speed difference); at high load, the
  reduced concurrency ceiling causes queue buildup

Suspect 2 (LOW confidence): **Llama-3 decode step is inherently slower**

- Different architecture may have different memory bandwidth requirements
- But this would cause proportional P50/P99 increase, not the observed disproportionate tail

**Phase 4 — Recommendation**:

- **Action**: Fix — increase GPU memory allocation for KV cache
- **Option A**: Enable KV cache quantization (FP8) — reduces KV cache per sequence by ~50%,
  restoring concurrency headroom. Minimal quality impact for KV cache specifically.
- **Option B**: Add GPU replicas to reduce per-replica QPS below the contention threshold.
  Estimated need: 2 additional replicas (from current 8 to 10).
- **Option C**: If neither is feasible quickly, rollback to Llama-2-70B while preparing the
  fix. Rollback cost: loss of Llama-3 quality improvements.
- **Recommended**: Option A (KV cache FP8 quantization) — fastest, lowest cost, well-tested.
- **Rollback trigger**: If P99 does not drop below 400ms within 15 minutes of applying
  KV cache quantization.

**Verification plan**:

- Monitor P99 latency on the Grafana serving dashboard, 1-minute granularity
- Watch GPU memory utilization — should show increased free KV cache blocks
- Watch concurrent sequence count — should increase toward Llama-2 levels
- Re-evaluate in 1 hour; if P99 stable below 380ms, close the incident

## Key Principles

1. **Characterize before investigating.** Spend time understanding the shape of the regression
   before diving into causes. The percentile pattern alone eliminates entire categories.

2. **Correlation is not causation.** A deployment that happened at the same time as a latency
   increase is a suspect, not a root cause. Verify the mechanism — how specifically does this
   change cause this latency pattern?

3. **Percentile-specific regression is diagnostic.** P50 shift means every request is slower.
   P99-only shift means contention or interference affecting tail requests. This distinction
   changes the investigation entirely.

4. **Decompose latency into components.** TTFT (prefill-bound, compute-sensitive) and TPOT
   (decode-bound, memory-bandwidth-sensitive) respond to different root causes. Always
   decompose when possible.

5. **Non-linear effects dominate at scale.** Queuing latency is non-linear — a 10% QPS
   increase near capacity can cause 100% P99 increase. Always check if you are near a
   capacity cliff.

6. **Sometimes the right answer is "ship the regression."** If a model quality improvement
   causes a latency increase that stays within SLA, the business decision may be to accept it.
   Make the trade-off explicit rather than assuming latency must always decrease.

7. **Verify the fix, not just the theory.** A plausible mechanism is not proof. Define a
   verification plan with specific metrics and timelines before implementing any fix.

8. **Track the meta-pattern.** If latency regressions recur, the root cause may be a missing
   capacity planning process or a missing latency gate in the deployment pipeline.

## Domain Knowledge

### Latency Decomposition

- **TTFT (Time to First Token)**: Dominated by prefill computation. Scales with input length.
  Compute-bound — benefits from faster GPUs and tensor parallelism.
- **TPOT (Time Per Output Token)**: Dominated by decode step. Memory-bandwidth-bound for
  autoregressive generation. Each token requires reading full model weights from memory.
- **Total latency** = TTFT + (output_tokens × TPOT) + overhead (tokenization, detokenization,
  network, queue wait)

### KV Cache

- Memory per sequence = 2 × num_layers × hidden_dim × seq_len × precision_bytes
  (factor of 2 for keys and values)
- For GQA models, replace hidden_dim with num_kv_heads × head_dim (smaller than full
  hidden_dim)
- KV cache is the primary constraint on concurrent sequences in GPU memory
- KV cache quantization (FP8, INT8) can reduce memory by 50% with minimal quality impact
- PagedAttention (vLLM) allocates KV cache in blocks, reducing fragmentation but adding
  block management overhead

### Batching and Queuing

- **Static batching**: Waits for a full batch → high latency at low QPS
- **Continuous batching (iteration-level)**: New requests join the batch at each decode step.
  Masks latency at low QPS but hits a wall when batch size reaches memory limit.
- **Queue depth** grows non-linearly when arrival rate approaches service rate. At 90%
  utilization, mean queue length is 9× what it is at 50% utilization (M/M/1 queuing model).
- Max effective batch size = (GPU memory - model weights - activations) / KV cache per sequence

### GPU Behavior

- **Thermal throttling**: GPUs reduce clock speed at high temperatures. On sustained 100%
  utilization, throughput can drop 10-20% after 5-15 minutes. Check nvidia-smi temperature.
- **Memory bandwidth saturation**: Decode step for large models saturates HBM bandwidth.
  Adding more sequences to a batch does not increase per-token latency until bandwidth
  saturates, then it degrades.
- **Tensor parallelism overhead**: Splitting a model across GPUs adds all-reduce communication.
  Latency benefit diminishes beyond 4-8 GPUs for most model sizes due to communication cost.

### Quantization Effects

- **FP16 → INT8**: ~2× memory reduction, ~1.5-2× decode speedup (less bandwidth needed).
  Small accuracy impact for most models.
- **FP16 → INT4 (GPTQ/AWQ)**: ~4× memory reduction, significant decode speedup. Noticeable
  accuracy impact; may need calibration.
- **FP8 (Hopper+)**: ~2× memory reduction with hardware support, minimal accuracy impact.
  Requires H100/H200 or newer.
- Quantization helps most when decode is memory-bandwidth-bound (which it usually is for
  autoregressive generation of large models).

### Speculative Decoding

- Uses a small "draft" model to generate candidate tokens, verified in parallel by the large
  model. Reduces wall-clock latency when the draft model has high acceptance rate.
- Increases total compute (running two models) but reduces latency because verification is
  parallelized. Only helps when the bottleneck is memory bandwidth (decode), not compute.
- Acceptance rate depends on task difficulty and draft model quality. Typical: 60-85%.
- Net latency improvement: roughly (1 - 1/acceptance_rate × draft_overhead) — diminishing
  returns below ~70% acceptance rate.

### Common Regression Patterns

| Symptom | Likely Cause | Check |
|---|---|---|
| P50 up, all percentiles proportional | Model or compute change | Model version, GPU type |
| P99 up, P50 stable | Contention / queuing | QPS vs. capacity, batch size, KV cache headroom |
| TTFT up, TPOT stable | Prefill bottleneck | Input length distribution, TP degree |
| TPOT up, TTFT stable | Decode bottleneck | Model size, quantization, memory bandwidth |
| Latency spikes every N minutes | Periodic interference | Checkpointing, GC, log rotation |
| Latency up on specific replicas | Hardware or placement | GPU temperature, NVLink, co-location |
| Gradual increase over days | Leak or drift | Memory fragmentation, cache growth, traffic ramp |

## Related Skills

- Use `serving-incident-triage` when latency regression has become an acute outage, error spike, or customer-visible incident.
- Use `autoscaling-reviewer` when the suspected cause is replica count, cold start, scaling metric, or flapping.
- Use `oom-rootcause-analyzer` when latency changes stem from KV cache, model memory, fragmentation, or memory mitigation tradeoffs.
- Use `node-health-triage` when the regression is isolated to replicas on specific nodes or hardware telemetry is abnormal.
- Use `gpu-cost-attributor` when accepting or fixing the regression requires cost and efficiency tradeoff analysis.

## Common Mistakes

- Starting with suspected causes before characterizing onset, magnitude, percentiles, and scope.
- Treating temporal correlation as root cause without a mechanism and supporting evidence.
- Averaging latency instead of comparing P50, P95, P99, TTFT, TPOT, queue wait, and request size.
- Ignoring traffic distribution changes because total QPS appears stable.
- Recommending rollback without stating rollback cost, recovery time, and success metrics.
- Failing to define a verification window and rollback trigger for the proposed fix.

## Quality Checklist

- [ ] Regression characterization documents onset, magnitude, affected percentiles, scope, TTFT, and TPOT.
- [ ] Suspect ranking includes mechanism, evidence, evidence against, and confidence.
- [ ] Deployment, traffic, resource, and configuration timelines use the same clock.
- [ ] Recommendation states fix, rollback, or ship-the-regression with explicit tradeoffs.
- [ ] Verification plan defines success metric, dashboard/query, re-evaluation time, and escalation trigger.
- [ ] Missing data is listed if confidence is below HIGH.
