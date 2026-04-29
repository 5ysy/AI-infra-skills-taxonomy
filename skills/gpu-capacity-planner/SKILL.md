---
name: gpu-capacity-planner
description: Use when making GPU fleet expansion/contraction decisions, quarterly capacity planning, or budget-driven resource forecasting.
---

# GPU Capacity Planner

## Overview

Helps capacity planners make data-driven decisions about GPU fleet sizing. Analyzes historical utilization, demand forecasts, and budget constraints to produce actionable expansion/contraction recommendations.

This skill guides you through a structured 4-phase workflow: collecting and validating fleet data, analyzing utilization patterns, projecting future demand under multiple scenarios, and generating concrete expansion/contraction recommendations with budget impact estimates.

## When to Use

- Quarterly or annual GPU capacity planning cycles
- Sudden demand spikes requiring emergency expansion decisions
- Budget reviews requiring resource optimization
- New project onboarding requiring capacity reservation
- Hardware refresh / end-of-life replacement planning

### Do NOT use for

- Real-time scheduling decisions — use `scheduler-diagnoser`
- Per-job GPU allocation — use cluster scheduling tools
- Spot instance bidding strategy — use cloud cost optimization tools

## Inputs

All inputs are required unless marked optional.

| # | Input | Description | Source |
|---|-------|-------------|--------|
| 1 | **Historical GPU utilization** | Per-cluster or per-pool utilization rates over 30/60/90 days. Must include SM (streaming multiprocessor) activity, not just allocation status. | Monitoring system (Prometheus, Grafana, DCGM export) |
| 2 | **Job queue metrics** | Average queue depth, wait times, queue-to-run ratio over the same period. | Scheduler metrics (Slurm, Kubernetes, etc.) |
| 3 | **Current inventory** | GPU counts by type (A100-40GB, A100-80GB, H100-80GB, etc.), location/cluster, and age in months. | Fleet management DB or spreadsheet |
| 4 | **Project/team quotas** | Current allocations and actual usage per team or project. | Quota management system |
| 5 | **Demand forecast** *(optional)* | Planned new projects, model size trends, headcount growth projections. | Product/research roadmaps |
| 6 | **Budget constraints** *(optional)* | CapEx/OpEx limits, unit pricing per GPU type, cloud reserved instance pricing. | Finance team |
| 7 | **SLA requirements** *(optional)* | Maximum acceptable queue wait time, minimum availability targets. | Service agreements |

## The Process (Phased Workflow)

### Phase 1: Data Collection & Validation

**Goal:** Ensure all input data is present, consistent, and trustworthy before any analysis.

Steps:

1. **Collect all required inputs** listed above. For each input, record the source system, time range, and extraction date.

2. **Validate completeness:**
   - Check for gaps in time-series data (missing days/hours).
   - Verify all clusters and GPU pools are represented.
   - Confirm quota data covers all active teams.

3. **Normalize metrics:**
   - Convert all utilization to a common metric: SM activity percentage (not allocation percentage).
   - Align all time series to the same time range and granularity (hourly recommended).
   - Normalize GPU counts to a common unit if comparing across generations (e.g., "A100-equivalents" using performance ratios).

4. **Flag data quality issues:**
   - Missing data > 5% of time range → flag as LOW confidence.
   - Utilization reported as allocation-only (no SM data) → flag and note that true utilization is likely 20-40% lower.
   - Stale data (> 30 days old) → flag and recommend refresh before proceeding.
   - Inconsistent totals (inventory count ≠ sum of pool counts) → resolve before continuing.

5. **Produce a Data Quality Summary** listing each input, its confidence level (HIGH/MEDIUM/LOW), and any caveats.

### Phase 2: Utilization Analysis

**Goal:** Understand current fleet utilization patterns, identify bottlenecks and waste.

Steps:

1. **Compute per-pool statistics** over the analysis period:
   - Mean utilization
   - P50 (median) utilization
   - P90 utilization
   - P99 utilization
   - Standard deviation

2. **Classify each pool:**
   - **Under-utilized:** P50 < 40% — candidates for contraction or reallocation
   - **Well-utilized:** P50 40-75%, P90 < 85% — healthy range
   - **Over-utilized:** P90 > 85% — at risk of queueing, needs expansion or overflow
   - **Saturated:** P99 > 95% — active bottleneck, users are experiencing significant wait times

3. **Analyze temporal patterns:**
   - Weekday vs weekend utilization (training clusters often show 20-40% weekend drop)
   - Business hours vs off-hours patterns
   - Month-over-month growth trends

4. **Queue analysis:**
   - Average wait time per pool
   - Queue depth trends (growing = demand outpacing supply)
   - Queue-to-run ratio (> 2.0 indicates significant contention)

5. **Fragmentation analysis:**
   - Identify pools where small free fragments exist but jobs can't schedule (e.g., 3 free GPUs across 3 nodes but jobs need 4 on one node)
   - Calculate effective vs raw utilization (effective accounts for fragmentation)

6. **Quota vs actual usage:**
   - For each team, compare allocated quota to actual peak usage
   - Flag teams using < 50% of quota (over-allocated) or consistently hitting quota limits (under-allocated)
   - Calculate total "quota waste" = sum of (allocated - actual peak) across all teams

7. **Produce the Utilization Analysis Table** (see Output Format).

### Phase 3: Demand Projection

**Goal:** Forecast GPU demand over 3, 6, and 12 month horizons under multiple scenarios.

Steps:

1. **Calculate historical growth rate:**
   - Linear regression on monthly utilization over the analysis period.
   - Separate growth rates per pool/cluster (they often differ significantly).

2. **Define three scenarios:**

   | Scenario | Description | Growth modifier |
   |----------|-------------|-----------------|
   | **Conservative** | Organic growth only, no new large projects | Historical rate × 0.75 |
   | **Baseline** | Historical trends continue, known projects land | Historical rate × 1.0 + known projects |
   | **Aggressive** | All planned projects land, plus unplanned demand | Historical rate × 1.25 + all projects + buffer |

3. **Factor in known upcoming demand:**
   - New projects with estimated GPU requirements
   - Model size trends (larger models → more GPUs per job)
   - Team headcount growth (more researchers → more experiments)

4. **Apply unplanned demand buffer:**
   - Add 15-25% buffer to all scenarios (history shows unplanned demand always materializes)
   - Use 15% for stable organizations, 25% for fast-growing ones

5. **Project per-pool demand at 3, 6, and 12 months** for each scenario.

6. **Compare projected demand to current capacity:**
   - Identify when each pool hits capacity under each scenario ("runway")
   - Flag pools that hit capacity within one procurement lead time (critical)

7. **Produce the Demand Projection Table** (see Output Format).

### Phase 4: Recommendation Generation

**Goal:** Produce concrete, actionable recommendations with budget impact.

Steps:

1. **Expansion recommendations** — for each pool projected to exceed capacity:
   - Recommended GPU count and type to add
   - Timing (when to order, factoring procurement lead time)
   - Whether cloud burst, reserved instances, or on-prem expansion is appropriate
   - Priority: CRITICAL (runway < 1 lead time), HIGH (runway < 2 lead times), MEDIUM (runway < 4 lead times)

2. **Contraction/rebalancing recommendations** — for under-utilized pools:
   - GPUs that can be reallocated to over-utilized pools
   - Quota reductions for over-allocated teams
   - Pools that can be consolidated

3. **Budget impact calculation:**
   - CapEx for on-prem expansion (GPU cost + infrastructure: power, cooling, networking)
   - OpEx for cloud expansion (monthly reserved instance cost or on-demand estimate)
   - Savings from contraction or rebalancing
   - Net budget impact per scenario

4. **Quota adjustment recommendations:**
   - Specific per-team quota changes with justification
   - New quotas for onboarding projects

5. **Risk identification:**
   - Single-generation dependency (what if A100 supply dries up?)
   - Vendor concentration risk
   - Power/cooling constraints that could block expansion
   - Lead time risk (can you procure in time?)

6. **Produce the full Recommendation Report** (see Output Format).

## Output Format

The final output must be a structured markdown report with the following sections:

```markdown
# GPU Capacity Planning Report — {Period}

## Executive Summary

| Metric | Value |
|--------|-------|
| Total fleet size | {N} GPUs across {M} clusters |
| Overall utilization (P50/P90) | {X}% / {Y}% |
| Recommendation | {Expand / Hold / Contract} |
| Net budget impact (baseline) | {$X} |
| Planning horizon | {3/6/12} months |
| Data confidence | {HIGH/MEDIUM/LOW} |

{2-3 sentence summary of the key finding and top recommendation.}

## Utilization Analysis

| Cluster/Pool | GPU Type | Count | P50 | P90 | P99 | Avg Queue Wait | Classification |
|-------------|----------|-------|-----|-----|-----|----------------|----------------|
| ... | ... | ... | ... | ... | ... | ... | ... |

### Key Findings
- {Bullet points on utilization patterns, bottlenecks, waste}

### Quota Efficiency
| Team | Allocated | Peak Usage | Efficiency | Recommendation |
|------|-----------|------------|------------|----------------|
| ... | ... | ... | ... | ... |

## Demand Projection

| Pool | Current | +3mo Conservative | +3mo Baseline | +3mo Aggressive | +6mo Baseline | +12mo Baseline |
|------|---------|-------------------|---------------|-----------------|---------------|----------------|
| ... | ... | ... | ... | ... | ... | ... |

### Runway (months until capacity exhaustion)
| Pool | Conservative | Baseline | Aggressive |
|------|-------------|----------|------------|
| ... | ... | ... | ... |

## Recommendations

### Expansion Plan
| Priority | Pool | Action | GPU Type | Count | Timing | Est. Cost |
|----------|------|--------|----------|-------|--------|-----------|
| ... | ... | ... | ... | ... | ... | ... |

### Quota Adjustments
| Team | Current Quota | New Quota | Change | Justification |
|------|--------------|-----------|--------|---------------|
| ... | ... | ... | ... | ... |

### Risks
- {Identified risks with severity and mitigation}

## Assumptions & Data Quality Notes
- {List all assumptions made}
- {Data quality flags from Phase 1}
- {Confidence level for each major conclusion}
```

## Examples

### Worked Example: Mid-Size Training Organization

**Scenario:** Quarterly capacity review for an ML organization with 3 clusters.

**Input Data:**

Current inventory:
- `prod-training`: 256× A100-80GB, 8 nodes × 32 GPUs, US-East
- `prod-inference`: 128× H100-80GB, 16 nodes × 8 GPUs, US-East
- `dev`: 64× A100-40GB, 8 nodes × 8 GPUs, US-West

Utilization (last 90 days):

| Cluster | P50 | P90 | P99 | Avg Queue Wait |
|---------|-----|-----|-----|----------------|
| prod-training | 78% | 95% | 99% | 4.2 hours |
| prod-inference | 45% | 72% | 88% | 12 minutes |
| dev | 32% | 55% | 71% | 8 minutes |

Queue-to-run ratio: prod-training = 3.1, prod-inference = 1.2, dev = 0.8

Known upcoming demand: New large language model project requiring 64 GPUs for 3 months starting next quarter.

**Phase 2 — Utilization Analysis Results:**

- `prod-training`: **Saturated.** P90 of 95% and queue wait of 4.2 hours means researchers are routinely delayed. Queue-to-run ratio of 3.1 confirms severe contention. This is the critical bottleneck.
- `prod-inference`: **Well-utilized.** P50 of 45% looks low but inference workloads are bursty. P90 of 72% shows adequate headroom for traffic spikes. No action needed.
- `dev`: **Under-utilized.** P50 of 32% suggests over-allocation. However, dev clusters serve an important function for experimentation — some slack is acceptable. Recommend modest quota reduction, not contraction.

Quota analysis reveals Team Alpha uses 95% of their 80-GPU training quota while Team Beta uses only 40% of their 64-GPU quota.

**Phase 3 — Demand Projection (6-month horizon):**

Historical growth: prod-training demand growing ~20% per 6 months.

| Cluster | Current Need | +6mo Conservative (15%) | +6mo Baseline (20%) | +6mo Aggressive (30%) |
|---------|-------------|------------------------|--------------------|-----------------------|
| prod-training | 256 | 294 + 64 (new project) = 358 | 307 + 64 = 371 | 333 + 64 = 397 |
| prod-inference | 128 | 134 | 141 | 154 |
| dev | 64 | 64 | 67 | 72 |

Adding 20% unplanned demand buffer to baseline: prod-training needs ~445 A100-equivalent GPUs.

Runway at baseline: prod-training is **already at capacity** (P90 > 95%). Runway = 0 months.

**Phase 4 — Recommendations:**

```markdown
# GPU Capacity Planning Report — Q2 2025

## Executive Summary

| Metric | Value |
|--------|-------|
| Total fleet size | 448 GPUs across 3 clusters |
| Overall utilization (P50/P90) | 58% / 82% |
| Recommendation | Expand prod-training, rebalance dev |
| Net budget impact (baseline) | $1.2M CapEx + $45K/mo OpEx |
| Planning horizon | 6 months |
| Data confidence | HIGH |

prod-training is saturated with 4+ hour queue waits and a new LLM project landing next quarter. Immediate expansion of 64 A100-80GB GPUs is critical, with an additional 64 GPUs recommended within 6 months. Dev cluster quota should be rebalanced to recover 16 GPUs for reallocation.

## Utilization Analysis

| Cluster | GPU Type | Count | P50 | P90 | P99 | Avg Queue Wait | Classification |
|---------|----------|-------|-----|-----|-----|----------------|----------------|
| prod-training | A100-80GB | 256 | 78% | 95% | 99% | 4.2 hr | SATURATED |
| prod-inference | H100-80GB | 128 | 45% | 72% | 88% | 12 min | Well-utilized |
| dev | A100-40GB | 64 | 32% | 55% | 71% | 8 min | Under-utilized |

### Key Findings
- prod-training is the critical bottleneck — researchers lose an average of 4.2 hours per job to queueing
- prod-inference has healthy headroom for burst traffic
- dev cluster has ~16 GPUs of recoverable capacity through quota rebalancing
- Queue-to-run ratio of 3.1 on prod-training means 3 jobs waiting for every job running

### Quota Efficiency

| Team | Allocated | Peak Usage | Efficiency | Recommendation |
|------|-----------|------------|------------|----------------|
| Team Alpha | 80 A100 | 76 A100 | 95% | Increase to 96 |
| Team Beta | 64 A100 | 26 A100 | 40% | Reduce to 40 |
| Team Gamma | 48 A100 | 44 A100 | 92% | Hold |
| Inference Serving | 128 H100 | 92 H100 | 72% | Hold |
| Dev (shared) | 64 A100-40 | 44 A100-40 | 69% | Reduce to 48 |

## Demand Projection

| Pool | Current | +3mo Baseline | +6mo Baseline | +6mo Aggressive |
|------|---------|---------------|---------------|-----------------|
| prod-training | 256 | 320 (incl. new project) | 371 | 397 |
| prod-inference | 128 | 134 | 141 | 154 |
| dev | 64 | 64 | 67 | 72 |

### Runway
| Pool | Conservative | Baseline | Aggressive |
|------|-------------|----------|------------|
| prod-training | 0 months (already saturated) | 0 months | 0 months |
| prod-inference | >12 months | >12 months | 9 months |
| dev | >12 months | >12 months | >12 months |

## Recommendations

### Expansion Plan

| Priority | Pool | Action | GPU Type | Count | Timing | Est. Cost |
|----------|------|--------|----------|-------|--------|-----------|
| CRITICAL | prod-training | On-prem expansion | A100-80GB | 64 | Order immediately (12-week lead) | $960K CapEx |
| HIGH | prod-training | Cloud burst (interim) | A100-80GB | 32 | Activate now | $38K/mo OpEx |
| MEDIUM | prod-training | Phase 2 on-prem | A100-80GB | 64 | Order at +3 months | $960K CapEx |

### Quota Adjustments

| Team | Current Quota | New Quota | Change | Justification |
|------|--------------|-----------|--------|---------------|
| Team Alpha | 80 | 96 | +16 | Consistently at 95% utilization |
| Team Beta | 64 | 40 | -24 | Only using 40% of allocation |
| New LLM Project | 0 | 64 | +64 | New project starting Q3 |
| Dev (shared) | 64 | 48 | -16 | 32% P50 indicates over-allocation |

### Risks
- **Procurement lead time (HIGH):** 12-week on-prem lead time means Q3 project may start before new GPUs arrive. Cloud burst mitigates this but at higher OpEx.
- **Single-generation dependency (MEDIUM):** Fleet is 71% A100. Consider H100 for next expansion to diversify and gain 2-3× performance per GPU for transformer workloads.
- **Power capacity (LOW):** Verify data center has headroom for additional 64 GPUs (~42 kW at 700W TDP per A100 node). Contact facilities team before ordering.

## Assumptions & Data Quality Notes
- Utilization data sourced from DCGM/Prometheus, measuring SM activity (not allocation). Confidence: HIGH.
- Queue metrics from Slurm scheduler. 2 days of missing data in week 6 — filled with weekly average. Confidence: HIGH.
- New LLM project GPU estimate provided by project lead. Confidence: MEDIUM — could range 48-96 GPUs.
- Budget pricing based on Q1 vendor quotes. On-prem cost includes GPU + server + networking, excludes facilities upgrades.
- Growth rate of 20% per 6 months based on 9-month trend. Confidence: MEDIUM — limited historical window.
```

## Key Principles

- **Always present multiple scenarios, never a single-point forecast.** Decision-makers need to understand the range of outcomes. Present conservative, baseline, and aggressive projections for every metric.
- **Flag data quality issues upfront.** Bad data leads to bad recommendations. Always produce a data quality assessment before analysis, and attach confidence levels to every conclusion.
- **Separate "need" from "want."** Teams request quota based on aspirations; capacity planning must be based on actual utilization. Compare requested/allocated quotas to real peak usage.
- **Account for procurement lead time.** If on-prem GPUs take 12 weeks to procure, you must plan 12+ weeks ahead. A recommendation that arrives after the deadline is useless. Always flag when runway < lead time.
- **Consider fleet diversity risk.** Depending entirely on one GPU generation or one vendor creates supply chain risk. Recommend diversification where practical.
- **Distinguish compute vs memory bottlenecks.** A pool at 60% SM utilization but 95% memory utilization has a very different expansion strategy than the reverse.
- **Budget recommendations must be actionable.** Include specific costs, timing, and trade-offs — not vague guidance. Decision-makers need dollar amounts and dates.

## Domain Knowledge

### GPU Utilization Measurement

- **SM activity** (streaming multiprocessor occupancy) is the correct measure of GPU compute utilization. Allocation-based metrics (is the GPU assigned to a job?) consistently overstate true utilization by 20-40%.
- **Memory utilization** tells a different story than compute utilization. A job can consume 95% of GPU memory while only using 30% of SMs (common with large model inference). Both must be tracked.
- NVIDIA DCGM (Data Center GPU Manager) provides both metrics. If only allocation data is available, discount by 25-35% to estimate true utilization.

### GPU Performance Comparisons

GPU generations are not 1:1 interchangeable. Use these approximate ratios for transformer workload capacity planning:

| GPU | Relative Performance (FP16/BF16 Transformers) | Memory |
|-----|-----------------------------------------------|--------|
| A100-40GB | 1.0× (baseline) | 40 GB |
| A100-80GB | 1.0× | 80 GB |
| H100-80GB | 2.0–3.0× | 80 GB |
| H200 | 2.5–4.0× | 141 GB |

When planning, convert fleet to "A100-equivalent" units for demand comparison, but recommend specific GPU types in final recommendations based on workload requirements.

### Fragmentation

Fragmentation occurs when free GPUs are scattered across nodes in quantities too small for pending jobs. Example: 12 GPUs free across 6 nodes (2 each), but all queued jobs need 8 GPUs on a single node. Effective utilization is 100% even though raw utilization is only 85%.

Common fragmentation causes:
- Jobs requesting non-power-of-2 GPU counts (3, 5, 6, 7 GPUs)
- Mixed small and large jobs on the same pool
- Gang-scheduling failures leaving partial allocations

### Cost and Procurement

- **Cloud on-demand:** Available in minutes, highest unit cost, best for burst/temporary needs.
- **Cloud reserved instances (1–3 year):** Available in days to weeks, 30–60% discount vs on-demand, requires commitment.
- **On-premises:** 8–16 week procurement lead time, lowest long-term unit cost, requires facilities (power, cooling, space, networking).
- **Spot/preemptible instances:** 60-90% discount vs on-demand, but can be reclaimed with 30-second notice. Suitable only for fault-tolerant, checkpoint-friendly workloads.

### Infrastructure Constraints

Even with budget approval, expansion can be blocked by physical constraints:
- **Power:** Each A100 node draws ~6.5 kW, each H100 node ~10.2 kW. Data center power is often the binding constraint.
- **Cooling:** GPU racks require significant cooling capacity. Liquid cooling for H100/H200 may require facilities upgrades.
- **Networking:** Multi-node training requires high-bandwidth, low-latency interconnects (InfiniBand NDR or equivalent). Network fabric expansion has its own lead time.
- **Space:** Physical rack space in the data center may be limited.

Always ask about these constraints when generating expansion recommendations for on-premises deployments.

### Queue Health Heuristics

| Queue-to-Run Ratio | Wait Time | Assessment |
|---------------------|-----------|------------|
| < 1.0 | < 5 min | Healthy — capacity exceeds demand |
| 1.0–2.0 | 5–30 min | Normal — acceptable contention |
| 2.0–3.0 | 30 min–2 hr | Elevated — users noticing delays |
| 3.0–5.0 | 2–8 hr | High — productivity impact, expansion needed |
| > 5.0 | > 8 hr | Critical — significant researcher downtime |

## Related Skills

- Use `scheduler-diagnoser` when the immediate problem is pending jobs, queue backlog, or scheduling failure rather than long-range capacity planning.
- Use `gpu-cost-attributor` when the question is spend attribution, chargeback, or waste recovery instead of fleet sizing.
- Use `autoscaling-reviewer` for inference replica policy and cold-start tradeoffs.
- Use `distributed-training-profiler` when demand can be reduced by improving training efficiency before buying more GPUs.
- Use `ai-infra-oncall-copilot` when capacity symptoms appear during an active incident and severity or escalation is unclear.

## Common Mistakes

- Treating allocated GPU-hours as utilization evidence. Allocation can hide idle GPUs, blocked data loaders, and inefficient jobs.
- Producing a single forecast without conservative, baseline, and aggressive scenarios.
- Ignoring procurement, power, cooling, networking, and rack-space lead times.
- Comparing GPU generations as 1:1 capacity without workload-specific conversion assumptions.
- Recommending expansion before checking quota waste, fragmentation, and recoverable idle capacity.
- Hiding weak input data. Low-confidence telemetry must be called out before recommendations.

## Quality Checklist

- [ ] Every recommendation is backed by utilization, queue, quota, inventory, forecast, or budget evidence.
- [ ] Data quality and missing inputs are listed with HIGH/MEDIUM/LOW confidence.
- [ ] Forecasts include conservative, baseline, and aggressive scenarios.
- [ ] Expansion timing accounts for procurement and facilities lead time.
- [ ] Rebalancing and quota adjustments are evaluated before new capacity purchases.
- [ ] Budget impact includes assumptions and distinguishes CapEx, OpEx, and savings.
