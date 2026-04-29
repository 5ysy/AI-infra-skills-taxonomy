---
name: gpu-cost-attributor
description: Use when GPU or compute costs need attribution, budget overruns appear, chargeback/showback reports are due, or waste is suspected.
---

# GPU Cost Attributor

## Overview

Attributes GPU and compute costs to teams, projects, and jobs across an organization's
infrastructure. Identifies wasted resources — idle allocations, zombie jobs, oversized
requests — and provides actionable optimization recommendations with estimated savings.

This skill bridges the gap between raw billing data and actionable cost intelligence.
Most organizations know their total GPU spend but cannot answer basic questions like
"which team is wasting the most?" or "what's the ROI on that training run?" This skill
produces those answers.

The core workflow: aggregate costs by organizational unit, identify waste categories,
score efficiency across comparable workloads, and recommend concrete optimizations
ranked by savings-to-effort ratio.

## When to Use

**Use this skill when:**

- Conducting monthly or quarterly GPU/compute cost reviews
- Investigating budget overruns or unexpected spend increases
- Identifying top cost drivers across teams and projects
- Evaluating ROI of specific training runs or inference deployments
- Justifying infrastructure investment or headcount requests
- Building chargeback or showback reporting for internal teams
- Preparing cost data for executive or finance review
- Benchmarking cost efficiency across teams doing similar work

**Do NOT use this skill for:**

- Real-time capacity planning or scheduling decisions — use `gpu-capacity-planner`
- Optimizing individual job performance or profiling — use `distributed-training-profiler`
- Debugging GPU hardware failures or errors — use `node-health-triage`
- Selecting instance types for new workloads — use `gpu-capacity-planner`
- Network or storage cost analysis (this skill focuses on GPU compute)

## Inputs

### 1. Cost and Billing Data

- GPU-hours consumed by instance type (e.g., A100-80GB, H100, L4)
- Cloud billing exports (AWS CUR, GCP billing export, Azure cost data)
- Internal chargeback or showback rates if on-prem
- Pricing tier breakdown: on-demand, spot/preemptible, reserved, committed use

### 2. Job and Workload Records

- Job names, IDs, submission timestamps, completion timestamps
- Job owners (user, service account)
- Resource requests vs actual allocation (GPUs requested, GPUs used)
- Job duration and status (completed, failed, running, killed)
- Job type classification (training, inference, experimentation, CI/CD, notebook)

### 3. Project and Team Tags

- Organizational hierarchy: org → team → project → job
- Tagging scheme and coverage (what % of jobs are tagged)
- Cost center or budget codes if available
- Shared infrastructure designations (platform, monitoring, storage)

### 4. Utilization Metrics

- Per-job GPU utilization: SM (streaming multiprocessor) activity percentage
- GPU memory usage: allocated vs peak vs average
- Tensor core utilization where available
- CPU and host memory utilization (for data loading bottlenecks)
- Sampling interval and data completeness

### 5. Spot and Preemptible Usage

- Spot vs on-demand breakdown by job type and team
- Spot interruption history (frequency, timing, impact)
- Spot pricing history for the analysis period
- Fallback behavior: do interrupted jobs retry on on-demand?

### 6. Time Period

- Analysis window: week, month, quarter, or custom range
- Comparison period for trend analysis (previous month, same quarter last year)
- Any known anomalies in the period (outages, reorgs, product launches)

## The Process (Phased Workflow)

### Phase 1 — Cost Aggregation

**Goal:** Build a complete, normalized cost picture broken down by organizational unit.

**Steps:**

1. **Ingest billing and job data**
   - Load billing records for the target time period
   - Join billing data with job metadata (owner, team, project tags)
   - Flag untagged or unattributable spend — report as "unattributed overhead"

2. **Normalize to GPU-hours at standard rate**
   - Convert all instance types to a common unit (e.g., A100-equivalent GPU-hours)
   - Apply normalization factors for different GPU generations:
     - H100 ≈ 2.5x A100 (for training workloads)
     - L4 ≈ 0.3x A100 (for inference workloads)
     - T4 ≈ 0.15x A100
   - Document normalization assumptions explicitly

3. **Handle multi-GPU and fractional allocations**
   - Multi-GPU jobs: attribute full allocation to the job owner
   - MIG (Multi-Instance GPU) or fractional GPU: attribute proportional share
   - Gang-scheduled jobs: group as single cost unit

4. **Allocate shared infrastructure overhead**
   - Identify shared costs: cluster management, monitoring, networking, storage
   - Distribute overhead proportionally by team GPU-hours consumed
   - Alternatively, allocate as a flat platform tax (document the method)
   - Typical overhead: 10-15% of total GPU compute cost

5. **Produce cost attribution table**
   - Aggregate by: team → project → job type
   - Include: GPU-hours, dollar cost, % of total spend
   - Sort by cost descending at each level

**Validation checks:**
- Sum of attributed costs should equal total bill (within 2% tolerance)
- No team should show negative cost
- Unattributed spend should be <15% (flag if higher — tagging problem)

### Phase 2 — Waste Identification

**Goal:** Find money being spent on resources that produce no value.

**Waste categories to scan for:**

1. **Idle allocations (< 10% GPU utilization)**
   - Jobs with GPUs allocated but SM activity below 10% for >80% of their runtime
   - Common causes: data loading bottlenecks, poor parallelism, forgotten notebooks
   - Calculate: hours idle × rate = wasted dollars
   - Threshold tuning: 10% is default; adjust for known workload patterns

2. **Zombie jobs (running but making no progress)**
   - Jobs running longer than 3x their expected duration with no output
   - Jobs with no checkpoint writes for >2x checkpoint interval
   - Jobs consuming GPU but with flatlined loss curves
   - Stale interactive sessions and notebooks (no cell execution in >4 hours)
   - Calculate: hours since last useful work × rate = wasted dollars

3. **Oversized requests (allocated >> used)**
   - Jobs requesting N GPUs but peak utilization shows M would suffice (M < N)
   - Rule of thumb: if peak GPU memory usage is <50% of allocated, likely oversized
   - Example: requested 8x A100, only 2 show >10% utilization
   - Calculate: (allocated - needed) × hours × rate = wasted dollars

4. **Failed job waste**
   - Jobs that failed after consuming significant resources
   - Repeated failures of the same job (lack of pre-flight checks)
   - Calculate: GPU-hours consumed before failure × rate = wasted dollars
   - Note: some failure is expected in experimentation — flag patterns, not one-offs

5. **Duplicate or redundant work**
   - Multiple teams running identical or near-identical training jobs
   - Repeated data preprocessing that could be cached
   - Multiple copies of the same model serving independently

**For each waste instance, record:**
- Category, job/resource ID, owner/team
- Duration of waste, GPU-hours wasted, dollar cost
- Root cause (if determinable)
- Whether it is still ongoing (actionable now)

### Phase 3 — Efficiency Scoring

**Goal:** Benchmark cost-effectiveness across comparable workloads and teams.

**Steps:**

1. **Define cost-per-useful-unit metrics**
   - Training: cost per 1B tokens processed, cost per 1M training samples
   - Inference: cost per 1M requests served, cost per 1K tokens generated
   - Experimentation: cost per experiment completed
   - Choose metrics appropriate to the organization's workload mix

2. **Calculate efficiency scores per team and project**
   - For each team: total cost ÷ total useful output = cost per unit
   - Normalize across teams doing similar work
   - Rank teams by efficiency (lower cost per unit = more efficient)

3. **Identify efficiency outliers**
   - Teams >2x the median cost per unit for similar workloads — investigate
   - Teams <0.5x the median — study for best practices to share
   - Account for legitimate differences (model size, data complexity, experimentation)

4. **Track efficiency over time**
   - Is cost per unit improving or degrading month over month?
   - Are new projects starting efficient or growing into efficiency?
   - Correlation between team size and efficiency

**Caveats:**
- Efficiency scoring requires comparable workloads — don't compare training to inference
- Low cost per unit is not always better (could indicate under-investment)
- New projects and R&D have legitimately higher cost per unit — normalize for maturity

### Phase 4 — Optimization Recommendations

**Goal:** Produce prioritized, actionable recommendations with expected savings.

**Recommendation categories (ordered by typical ROI):**

1. **Kill zombie jobs and stale sessions**
   - Effort: trivial (automated script or manual kill)
   - Risk: low (verify no critical long-running jobs misclassified)
   - Savings: immediate, typically 5-15% of total waste
   - Action: provide list of job IDs to terminate with owner notification

2. **Right-size GPU requests**
   - Effort: low (update job configs, may need testing)
   - Risk: low (can monitor and revert)
   - Savings: typically the largest single category, 15-30% of addressable waste
   - Action: for each oversized job, recommend specific GPU count and type
   - Example: "Job X requests 8x A100 but peaks at 2 — reduce to 2x A100"

3. **Move eligible workloads to spot/preemptible**
   - Effort: medium (need checkpointing, retry logic)
   - Risk: medium (interruptions can delay jobs)
   - Savings: 50-70% on moved workloads
   - Action: identify training jobs with checkpointing that can tolerate interruption
   - Calculate net savings: spot discount minus interruption/retry overhead

4. **Consolidate fragmented allocations**
   - Effort: medium (scheduling changes, possible job refactoring)
   - Risk: low-medium
   - Savings: reduce fragmentation waste (idle fractional GPUs)
   - Action: identify teams with many small allocations that could be batched

5. **Schedule off-peak and time-shift flexible workloads**
   - Effort: low-medium (scheduling policy changes)
   - Risk: low (jobs still complete, just delayed)
   - Savings: lower spot prices during off-peak; better cluster utilization
   - Action: identify non-urgent jobs (batch processing, retraining) for off-peak

6. **Adopt reserved instances or committed use discounts**
   - Effort: medium (requires commitment and forecasting)
   - Risk: medium (locked in if demand changes)
   - Savings: 30-50% on baseline steady-state usage
   - Action: identify minimum baseline GPU demand; recommend reservation level

7. **Architecture and workflow changes (long-term)**
   - Effort: high (engineering work required)
   - Risk: varies
   - Examples: mixed-precision training, gradient checkpointing, distillation,
     caching preprocessed data, model compression for inference
   - Savings: 20-50% but requires significant investment

**For each recommendation, provide:**
- Description of the action
- Affected jobs/teams/resources
- Estimated monthly savings (dollars)
- Implementation effort (trivial / low / medium / high)
- Risk level (low / medium / high)
- Prerequisites or dependencies

## Output Format

The final deliverable is a structured cost attribution report containing the following
sections. Adapt depth and detail to the audience (executive summary for leadership,
full tables for engineering).

### Executive Summary

```
## Executive Summary — GPU Cost Report [{period}]

Total GPU Spend:        ${total}
Top Spender:            {team} (${amount}, {%} of total)
Total Identified Waste: ${waste} ({%} of total spend)
Recoverable Savings:    ${recoverable}/month
Efficiency Trend:       {improving|stable|degrading} vs prior period
```

### Cost Attribution Table

```
| Team       | Project        | GPU-Hours | Cost ($) | % Total | Avg Util% | Trend |
|------------|----------------|-----------|----------|---------|-----------|-------|
| ML Platform| Training Infra | 45,200    | 180,800  | 32%     | 52%       | +8%   |
| Search     | Ranking Model  | 22,100    | 88,400   | 16%     | 44%       | -3%   |
| NLP        | LLM Fine-tune  | 18,500    | 74,000   | 13%     | 61%       | +15%  |
| ...        | ...            | ...       | ...      | ...     | ...       | ...   |
| Unattrib.  | —              | 4,300     | 17,200   | 3%      | —         | —     |
| **Total**  |                | 141,000   | 564,000  | 100%    | 47%       | +5%   |
```

### Waste Analysis Table

```
| Category           | Instances | GPU-Hours | Cost ($) | Recoverable ($) | Top Offender      |
|--------------------|-----------|-----------|----------|------------------|-------------------|
| Idle Allocations   | 34        | 8,200     | 32,800   | 29,500           | Team-X / job-abc  |
| Zombie Jobs        | 12        | 5,100     | 20,400   | 20,400           | Team-Y / job-def  |
| Oversized Requests | 28        | 11,400    | 45,600   | 34,200           | Team-Z / job-ghi  |
| Failed Job Waste   | 156       | 3,800     | 15,200   | 7,600            | Team-X / pipeline |
| **Total**          | **230**   | **28,500**| **114,000**| **91,700**     |                   |
```

### Optimization Recommendations

```
| # | Action                          | Savings ($/mo) | Effort  | Risk   | Owner   |
|---|----------------------------------|----------------|---------|--------|---------|
| 1 | Kill 12 zombie jobs              | 20,400         | Trivial | Low    | SRE     |
| 2 | Right-size 28 oversized requests | 34,200         | Low     | Low    | Teams   |
| 3 | Move batch training to spot      | 22,000         | Medium  | Medium | MLOps   |
| 4 | Consolidate dev GPU pools        | 8,500          | Medium  | Low    | Infra   |
| 5 | Reserve baseline H100 capacity   | 15,000         | Medium  | Medium | Finance |
```

### Trend Analysis

```
| Month   | Total Spend | GPU-Hours | Avg Util% | Waste % | Cost/Unit |
|---------|-------------|-----------|-----------|---------|-----------|
| Jan     | $520K       | 130,000   | 44%       | 22%     | $0.42     |
| Feb     | $545K       | 136,250   | 46%       | 20%     | $0.40     |
| Mar     | $564K       | 141,000   | 47%       | 19%     | $0.38     |
| Trend   | +4.2%/mo    | +4.2%/mo  | +1.5pt/mo | -1.5pt  | -5%/mo    |
```

## Examples

### Example: Quarterly Cost Review for ML Organization

**Scenario:** A mid-size ML org spends ~$400K/month on GPU compute across 6 teams.
Finance has flagged a 25% YoY increase and wants justification.

**Phase 1 — Cost Aggregation Results:**

```
Total Q3 Spend: $1,200,000 (3 months)
Monthly Average: $400,000

Breakdown by team:
- ML Platform (training):  $180K/mo — 3 large training runs
- Search (ranking):         $80K/mo — continuous retraining + serving
- NLP (fine-tuning):        $60K/mo — LLM experiments
- Vision (inference):       $40K/mo — production serving
- Data Science (notebooks): $25K/mo — ad-hoc experimentation
- Unattributed:             $15K/mo — shared infra overhead
```

**Phase 2 — Waste Identification:**

```
Total Waste Identified: $140K/month (35% of spend)

- $60K: Zombie jobs — 8 training runs stuck for >72hrs, no checkpoint progress
        Root cause: OOM errors causing silent hangs (no alerting configured)
        Action: Kill immediately, add health-check monitoring

- $45K: Oversized requests — Data Science team requesting 8-GPU nodes for
        single-GPU notebook workloads. Average utilization: 12%
        Action: Set default request to 1 GPU, require justification for >2

- $20K: Idle allocations — Reserved dev cluster running 24/7, used 6hrs/day
        Action: Implement auto-scaling or scheduled shutdown (nights/weekends)

- $15K: Failed job retries — Search team's pipeline failing on data validation,
        retrying 5x before alerting. Each retry burns 30 GPU-minutes.
        Action: Add pre-flight data validation check
```

**Phase 3 — Efficiency Scoring:**

```
Cost per 1B tokens trained:
- ML Platform:  $850  (efficient — large runs amortize overhead)
- NLP:          $1,200 (acceptable — smaller runs, more experimentation)
- Search:       $2,100 (high — investigate data pipeline bottleneck)

Median: $1,050
Outlier: Search team at 2x median — data loading is 60% of job time
```

**Phase 4 — Recommendations:**

```
1. Kill zombie jobs                    → Save $60K/mo (immediate)
2. Right-size Data Science requests    → Save $35K/mo (1 week)
3. Auto-scale dev cluster              → Save $15K/mo (2 weeks)
4. Fix Search data pipeline            → Save $20K/mo (1 sprint)
5. Add pre-flight validation to Search → Save $10K/mo (1 week)

Total recoverable: $140K/month ($1.68M/year)
Quick wins (< 1 week): $95K/month
```

**Executive Narrative:**

> GPU spend increased 25% YoY, but 35% of current spend ($140K/month) is waste.
> Implementing the top 3 recommendations (all low-effort, low-risk) recovers $110K/month,
> which more than offsets the YoY increase. The remaining justified spend grew 15% YoY,
> in line with the 2x increase in model training volume.

## Key Principles

### Allocation vs Utilization
- Chargeback systems typically charge on **allocation** (GPUs reserved)
- Optimization opportunities live in the gap between allocation and **utilization**
- Always report both: allocation cost is what you pay, utilization is what you use
- The gap between them is your optimization opportunity

### Zombie Jobs Are Free Money
- Every organization has them — jobs running with no progress
- They are the easiest waste to recover: just kill them
- Invest in automated detection: no checkpoint for >2x interval → alert → auto-kill
- Typical savings: 5-15% of total spend just from zombie detection

### Right-Sizing Is the Highest-ROI Optimization
- Easy to implement (change a config), low risk (monitor and revert)
- Most users request "what worked last time" regardless of actual need
- Default GPU requests should be minimal; scaling up should require justification
- Tooling: auto-recommend GPU count based on historical peak utilization

### Spot Is Not Free
- 50-70% cheaper but comes with interruption risk (5-10% rate)
- Account for: retry overhead, lost partial work, checkpoint storage costs
- Net savings after interruption costs is typically 40-60%
- Best for: fault-tolerant training with frequent checkpoints
- Worst for: time-critical inference, jobs without checkpointing

### Transparency and Reproducibility
- Every number in the report should be traceable to source data
- Document all normalization factors, assumptions, and allocation methods
- Teams will dispute charges — you need an audit trail
- Publish methodology alongside results so teams can self-serve

### Optimization Has Tiers
- **Tier 1 — Kill waste** (easy, immediate): zombies, idle, failed retries
- **Tier 2 — Right-size** (low effort, fast): reduce allocations, spot migration
- **Tier 3 — Architecture** (high effort, slow): mixed precision, distillation, caching
- Always exhaust Tier 1 before investing in Tier 3

## Domain Knowledge

### Cloud GPU Pricing (approximate, varies by provider and region)

| GPU          | On-Demand ($/hr) | Spot ($/hr) | Reserved 1yr ($/hr) |
|--------------|-------------------|-------------|----------------------|
| A100 80GB    | $8-12             | $1.50-3.50  | $5-7                 |
| H100 80GB    | $12-18            | $3-6        | $8-12                |
| L4           | $0.80-1.20        | $0.25-0.50  | $0.50-0.80           |
| T4           | $0.35-0.75        | $0.10-0.25  | $0.25-0.50           |
| A10G         | $1.00-1.50        | $0.30-0.60  | $0.70-1.00           |

*Prices fluctuate. Always use actual billing data, not list prices.*

### On-Prem TCO Components

- **Hardware depreciation:** 3-5 year amortization (typically 40-50% of TCO)
- **Power:** $0.05-0.15/kWh × ~700W per GPU (A100) × PUE 1.2-1.5
- **Cooling:** included in PUE factor or separate HVAC costs
- **Rack space:** $500-2000/month per rack depending on facility
- **Networking:** InfiniBand fabric is expensive ($5-15K per switch port)
- **Operations labor:** system admins, on-call, maintenance (often underestimated)
- **Opportunity cost:** capital locked in hardware vs cloud flexibility

### Utilization Benchmarks

| Workload Type    | Typical Util% | Good Util%  | Notes                              |
|------------------|---------------|-------------|------------------------------------|
| Large Training   | 30-60%        | 50-70%      | Data loading, checkpointing pauses |
| Fine-tuning      | 40-65%        | 55-75%      | Smaller scale, less overhead       |
| Inference (prod) | 15-40%        | 30-50%      | Over-provisioned for peak/SLA      |
| Inference (batch)| 40-70%        | 60-80%      | Can saturate without latency SLA   |
| Notebooks/Dev    | 5-20%         | 15-30%      | Interactive, bursty usage          |
| CI/CD / Testing  | 20-50%        | 40-60%      | Short jobs, setup overhead         |

### Common Chargeback Design Problems

- **Charge on allocation, not utilization:** no incentive to right-size
- **No visibility:** teams don't know what they spend until bill arrives
- **Flat rates:** same price for spot and on-demand removes migration incentive
- **No tiering:** heavy users get same rate as light users
- **Stale budgets:** annual budgets don't adjust for actual usage patterns
- **Fix:** charge allocation at on-demand rate, offer credits for high utilization

### Multi-Tenancy Overhead

- Kubernetes/SLURM scheduling overhead: 2-5% of cluster capacity
- Monitoring and observability (Prometheus, Grafana, custom metrics): 1-3%
- Network isolation and security: 1-2%
- Storage for checkpoints and logs: variable but often 5-10% of compute cost
- **Total platform overhead: 10-15% is normal**

### Spot and Reserved Strategy

- **Spot instances:**
  - Best for: training with checkpointing, batch inference, experimentation
  - Savings: 50-70% vs on-demand
  - Interruption rate: 5-10% (varies by instance type and region)
  - Mitigation: checkpoint every 15-30 min, use spot-friendly frameworks

- **Reserved instances / committed use:**
  - Best for: steady-state baseline demand (inference serving, always-on clusters)
  - Savings: 30-50% vs on-demand (1yr) or 50-60% (3yr)
  - Risk: demand changes, hardware generations change
  - Strategy: reserve 60-70% of minimum baseline, spot for burst, on-demand for remainder

### Cost Optimization Decision Tree

```
Is the resource producing useful work?
├── No → Kill it (zombie, idle, stale)
│         Expected savings: 100% of that resource's cost
├── Yes, but oversized → Right-size
│         Expected savings: 30-60% of that resource's cost
├── Yes, correctly sized → Can it tolerate interruption?
│   ├── Yes → Move to spot/preemptible
│   │         Expected savings: 50-70%
│   └── No → Is demand steady?
│       ├── Yes → Reserve/commit
│       │         Expected savings: 30-50%
│       └── No → Keep on-demand, optimize scheduling
│                 Expected savings: 10-20%
└── All above done → Architecture optimization
          Expected savings: 20-50% but high effort
```

## Related Skills

- Use `gpu-capacity-planner` when cost findings feed into fleet expansion, contraction, quota, or reservation planning.
- Use `distributed-training-profiler` when waste is caused by low MFU, poor scaling efficiency, or inefficient training jobs.
- Use `autoscaling-reviewer` when inference spend is driven by replica policy, cold starts, or over-provisioning.
- Use `scheduler-diagnoser` when waste is caused by fragmentation, queue behavior, or pending/running mismatch.
- Use `access-policy-reviewer` when unattributed spend, suspicious usage, or tenant boundary issues suggest governance risk.

## Common Mistakes

- Presenting total spend without attribution to teams, projects, job types, and unattributed overhead.
- Treating low utilization as waste without checking whether the workload has latency, burst, or fault-tolerance constraints.
- Comparing teams with fundamentally different workloads without normalization.
- Using list prices when actual billing, discounts, reservation rates, or spot interruptions are available.
- Recommending spot migration without checkpointing, retry, interruption, and deadline evidence.
- Reporting savings without owner, effort, risk, prerequisites, and confidence.

## Quality Checklist

- [ ] Attributed cost reconciles to total bill within the stated tolerance.
- [ ] Unattributed spend, tag coverage, normalization factors, and shared overhead method are documented.
- [ ] Waste categories include evidence, GPU-hours, dollars, owner, and whether waste is ongoing.
- [ ] Efficiency comparisons are only made across comparable workloads or clearly normalized.
- [ ] Recommendations include monthly savings, effort, risk, owner, prerequisites, and confidence.
- [ ] Every financial number is traceable to billing, job, utilization, or pricing evidence.
