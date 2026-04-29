---
name: distributed-training-profiler
description: Use when distributed training throughput is low, scaling efficiency is poor, step time has regressed, or MFU is below target.
---

# Distributed Training Profiler

## Overview

Analyzes distributed training performance to identify bottlenecks and optimize throughput.
Breaks down step time into compute, communication, data loading, and memory components,
then recommends optimizations in priority order.

This skill operates on profiling data — not guesses. It requires measured timings,
traces, or at minimum step-time breakdowns to produce actionable recommendations.
The output is a structured report with a bottleneck decomposition, optimization
priority matrix, and specific configuration changes ranked by expected impact.

## When to Use

- Throughput below expectations for model size and hardware
- Scaling efficiency less than 1.8x when doubling GPU count (N → 2N)
- Step time regression after code, config, or infrastructure changes
- Evaluating parallelism strategy choices (DP / TP / PP / FSDP / ZeRO)
- Pre-launch performance validation before committing to a long training run
- MFU significantly below target (< 40% for large models)

### When NOT to Use

- **Job failures or crashes** → use `training-job-debugger`
- **Out-of-memory errors** → use `oom-rootcause-analyzer`
- **Numerical instability / loss spikes** → use `training-job-debugger`
- **Single-GPU performance only** → standard PyTorch profiling guides apply

## Inputs

Gather as many of the following as available before starting analysis:

### 1. Step Time Breakdown
Wall-clock time per training step decomposed into:
- Forward pass time
- Backward pass time
- Optimizer step time
- Communication time (allreduce, allgather, reduce-scatter)
- Data loading time (time GPU waits for next batch)

### 2. Profiling Trace
- **PyTorch Profiler** trace (`torch.profiler.profile`) — JSON/Chrome trace format
- **NVIDIA Nsight Systems** trace (`nsys profile`) — for kernel-level analysis
- At minimum: `torch.cuda.Event` timings around key phases

### 3. Cluster Topology
- GPU type and count (e.g., 64x H100 SXM5)
- Intra-node interconnect (NVLink generation, NVSwitch presence)
- Inter-node network (InfiniBand HDR/NDR, RoCE, bandwidth per link)
- Node count and GPUs per node

### 4. Parallelism Configuration
- Data parallelism degree (DP / DDP / FSDP)
- Tensor parallelism degree (TP)
- Pipeline parallelism degree (PP)
- FSDP sharding strategy and settings
- ZeRO stage (if using DeepSpeed)
- Gradient accumulation steps
- Gradient bucket size (DDP `bucket_cap_mb`)

### 5. Model Characteristics
- Parameter count
- Layer types and counts (attention, MLP, embedding)
- Hidden dimension, number of heads, number of layers
- Activation sizes per layer
- Sequence length and batch size

### 6. Scaling Experiment Data (optional)
- Throughput (tokens/sec or samples/sec) at different GPU counts
- Step time at each scale point
- This enables scaling efficiency analysis

## The Process (Phased Workflow)

### Phase 1 — Bottleneck Classification

**Goal:** Determine whether the workload is compute-bound, communication-bound,
data-bound, or memory-bound.

Steps:
1. Collect step time and decompose into categories:
   - `T_compute` = forward + backward time (GPU kernels executing)
   - `T_comm` = allreduce + allgather + reduce-scatter time
   - `T_data` = time GPU is idle waiting for data
   - `T_memory` = time in memory operations (recomputation, offloading, GC)
   - `T_overhead` = step time - (T_compute + T_comm + T_data + T_memory)
2. Calculate overlap ratio:
   - `overlap_ratio` = 1 - (T_step / (T_compute + T_comm + T_data))
   - Good overlap: > 0.3 — communication is hidden behind compute
   - Poor overlap: < 0.1 — communication is fully exposed
3. Identify the largest contributor to step time
4. Classify the bottleneck:
   - **Compute-bound**: T_compute > 70% of step time, GPU SM util > 80%
   - **Communication-bound**: T_comm > 30% of step time, or poor overlap ratio
   - **Data-bound**: T_data > 10% of step time (any GPU idle for data is suspect)
   - **Memory-bound**: excessive recomputation or frequent GC pauses

Output: Bottleneck classification with percentage breakdown.

### Phase 2 — Communication Analysis

**Goal:** Identify communication inefficiencies and topology mismatches.

Steps:
1. Break down communication by collective operation:
   - Allreduce (DDP gradient sync)
   - Allgather (FSDP parameter reconstruction)
   - Reduce-scatter (FSDP gradient reduction)
   - Point-to-point (PP micro-batch transfers)
2. Calculate theoretical vs actual bandwidth:
   - `theoretical_time` = message_size / link_bandwidth
   - `actual_time` = measured time from profiler
   - `bandwidth_efficiency` = theoretical_time / actual_time
   - Target: > 80% for large messages, lower acceptable for small messages
3. Check for stragglers:
   - Compare per-rank step times — variance > 5% indicates stragglers
   - Stragglers cause all ranks to wait (synchronous collectives)
4. Detect topology-unaware placement:
   - TP group spanning multiple nodes (should be intra-node only)
   - FSDP sharding across slow links
   - PP stages not respecting network hierarchy
5. Check NCCL configuration:
   - `NCCL_ALGO` — is the right algorithm selected for message size?
   - `NCCL_MIN_NCHANNELS` / `NCCL_MAX_NCHANNELS`
   - Tree vs ring algorithm selection

Key bandwidth references:
- Intra-node NVLink (H100/A100 NVSwitch): ~600 GB/s bidirectional
- Inter-node InfiniBand HDR: ~400 Gbps = ~50 GB/s
- Inter-node InfiniBand NDR: ~800 Gbps = ~100 GB/s
- 12:1 bandwidth gap between NVLink and single IB link

Output: Communication breakdown table, bandwidth efficiency per collective,
topology issues identified.

### Phase 3 — Compute Analysis

**Goal:** Determine if GPU compute resources are fully utilized.

Steps:
1. Check GPU SM (Streaming Multiprocessor) utilization:
   - Target: > 80% during compute phases
   - Low SM util with high step time = kernel launch overhead or synchronization
2. Check for kernel launch overhead:
   - Many small kernels → CPU-bound kernel dispatch
   - Solution: CUDA Graphs, torch.compile, kernel fusion
3. Identify unnecessary synchronization:
   - `torch.cuda.synchronize()` calls in the training loop
   - Synchronous operations breaking the CUDA stream pipeline
4. Verify mixed precision / Tensor Core usage:
   - Are matmuls running on Tensor Cores? (FP16/BF16/TF32)
   - Is autocast applied to the right operations?
   - Any operations falling back to FP32 unnecessarily?
5. Check for compute waste:
   - Activation recomputation overhead (gradient checkpointing)
   - Redundant computation across ranks
   - Padding waste in attention masks

Output: SM utilization assessment, Tensor Core usage status, compute waste identified.

### Phase 4 — Data Pipeline Analysis

**Goal:** Ensure the data pipeline never starves the GPU.

Steps:
1. Measure GPU idle time waiting for data:
   - Any nonzero time here is wasted GPU-hours (= wasted money)
   - Even 5% data idle at scale is significant
2. Check DataLoader configuration:
   - `num_workers`: should be >= 4, often 8-16 for large-scale training
   - `prefetch_factor`: should be >= 2
   - `pin_memory`: must be True for GPU training
   - `persistent_workers`: should be True to avoid respawn overhead
3. Measure I/O bandwidth:
   - Storage → CPU read bandwidth
   - CPU → GPU transfer bandwidth (PCIe, should be ~25 GB/s per GPU for Gen4)
   - Network storage bandwidth if using remote filesystem (NFS, Lustre, S3)
4. Check preprocessing overhead:
   - Tokenization happening on-the-fly vs pre-tokenized
   - Image augmentation on CPU vs GPU
   - Any Python GIL contention in data workers
5. Look for data loading anti-patterns:
   - Reading many small files instead of sequential/streaming reads
   - No data caching between epochs
   - Shuffle requiring full dataset scan

Output: Data pipeline assessment with specific config recommendations.

### Phase 5 — Optimization Recommendations

**Goal:** Produce a ranked list of optimizations with expected impact.

Steps:
1. For each identified bottleneck, generate specific recommendations
2. Estimate expected speedup for each recommendation:
   - Based on the bottleneck decomposition from Phase 1
   - A fix can only recover up to the time spent in that bottleneck
3. Assess implementation complexity (low / medium / high)
4. Assess risk (will this change training dynamics?)
5. Rank by: expected_speedup / complexity, highest first
6. If scaling experiment data is available:
   - Plot throughput vs GPU count
   - Identify the scaling knee
   - Recommend parallelism strategy changes

Output: Optimization priority matrix and specific config changes.

## Output Format

### Bottleneck Decomposition

```
Step Time Breakdown (measured):
├── Compute (forward + backward):  185 ms  (61.7%)
│   ├── Forward:                    62 ms  (20.7%)
│   └── Backward:                  123 ms  (41.0%)
├── Communication:                  78 ms  (26.0%)
│   ├── Allreduce (TP):             52 ms  (17.3%)
│   └── Allreduce (DP):             26 ms  (8.7%)
├── Optimizer step:                 18 ms  (6.0%)
├── Data loading wait:              12 ms  (4.0%)
└── Other overhead:                  7 ms  (2.3%)
Total step time:                   300 ms

Compute/Communication overlap:     15 ms  (19.2% of comm hidden)
Classification:                    COMMUNICATION-BOUND
```

### Optimization Priority Matrix

```
| # | Optimization                  | Expected Speedup | Complexity | Risk   |
|---|-------------------------------|-------------------|------------|--------|
| 1 | Fix TP placement (intra-node) | 1.6-1.8x          | Low        | None   |
| 2 | Enable comm/compute overlap   | 1.1-1.2x          | Medium     | None   |
| 3 | Increase DataLoader workers   | 1.04x             | Low        | None   |
| 4 | torch.compile for fusion      | 1.05-1.1x         | Medium     | Low    |
```

### Parallelism Strategy Recommendation

```
Current:  TP=8 (cross-node) × DP=8
Proposed: TP=8 (intra-node) × DP=8 (inter-node)

Expected scaling efficiency: 45% → ~85%
Expected throughput gain:    ~1.7x
```

### Specific Config Changes

Provide exact configuration diffs — environment variables, code changes,
or launcher arguments.

## Examples

### Example: 70B Model on 64x H100, 45% Scaling Efficiency

**Setup:**
- Model: 70B parameter LLM (80 layers, hidden=8192, heads=64)
- Hardware: 8 nodes × 8 H100 SXM5, NVSwitch intra-node, NDR InfiniBand inter-node
- Config: TP=8, DP=8, BF16 mixed precision, sequence length 4096, micro-batch 1
- Measured: 1450 tokens/sec/GPU (expected ~3200 at good efficiency)

**Phase 1 — Bottleneck Classification:**

```
Step Time Breakdown:
├── Compute (forward + backward):  185 ms  (41.1%)
├── Communication:                 218 ms  (48.4%)
│   ├── TP allreduce:              178 ms  (39.6%)
│   └── DP allreduce:               40 ms  (8.9%)
├── Optimizer step:                 22 ms  (4.9%)
├── Data loading wait:              14 ms  (3.1%)
└── Other overhead:                 11 ms  (2.4%)
Total step time:                   450 ms

Compute/Communication overlap:      8 ms  (3.7% of comm hidden)
Classification:                    COMMUNICATION-BOUND (48.4% in comm)
```

**Phase 2 — Communication Analysis:**

TP allreduce is the dominant cost at 178 ms. Investigating why:

```
TP allreduce analysis:
  Message size per allreduce:  ~128 MB (hidden_dim × seq_len × micro_batch × 2 bytes)
  Number of allreduces/step:   160 (2 per layer × 80 layers)
  Total data moved:            ~20 GB per step

  Theoretical time (NVLink 600 GB/s):   128 MB / 600 GB/s = 0.21 ms per op
  Theoretical total:                     0.21 ms × 160 = 33.6 ms
  Actual total:                          178 ms
  Bandwidth efficiency:                  18.9%  ← VERY LOW
```

Bandwidth efficiency of 18.9% is a red flag. Checking topology:

```
TP group rank assignment:
  TP group 0: [rank0(node0), rank1(node0), rank2(node1), rank3(node1),
               rank4(node2), rank5(node2), rank6(node3), rank7(node3)]

  PROBLEM: TP group spans 4 nodes!
  TP allreduce is using inter-node InfiniBand (~100 GB/s)
  instead of intra-node NVLink (~600 GB/s).
```

Root cause identified. The TP group assignment places ranks across nodes.
Each TP allreduce must traverse the inter-node network, which is 6x slower
than NVLink. With 160 allreduces per step, this is catastrophic.

```
Expected time with correct placement (NVLink):
  128 MB / 600 GB/s × 160 = 33.6 ms  (vs 178 ms actual)
  Savings: 144.4 ms per step
```

DP allreduce analysis (40 ms) is reasonable — gradient sync across 8 groups
over InfiniBand with large messages is expected at this scale.

**Phase 3 — Compute Analysis:**

```
SM utilization during compute phases:  76%
Tensor Core utilization:               68%
Kernel launch overhead:                ~3 ms/step (acceptable)
Mixed precision:                       BF16 active, no FP32 fallbacks detected
Activation recomputation:              enabled (expected ~33% overhead)
```

Compute is healthy but not stellar. The 76% SM utilization suggests some
opportunity with `torch.compile` but this is secondary to the communication fix.

**Phase 4 — Data Pipeline Analysis:**

```
DataLoader config:
  num_workers:       4      ← should be 8-16
  prefetch_factor:   2      ← acceptable
  pin_memory:        True   ← good
  persistent_workers: False ← should be True

GPU idle waiting for data: 14 ms (3.1%)
```

Minor issue. Increasing workers and enabling persistent workers should
eliminate the 14 ms idle time.

**Phase 5 — Optimization Recommendations:**

```
| # | Optimization                       | Speedup   | Complexity | Risk |
|---|------------------------------------|-----------|------------|------|
| 1 | Fix TP placement to intra-node     | ~1.7x     | Low        | None |
| 2 | Enable persistent_workers          | ~1.03x    | Low        | None |
| 3 | Increase num_workers to 12         | ~1.02x    | Low        | None |
| 4 | torch.compile (reduce kernels)     | ~1.05x    | Medium     | Low  |
| 5 | Tune gradient bucket size for DP   | ~1.01x    | Low        | None |
```

**Parallelism Strategy Recommendation:**

```
Current config:
  TP=8 (cross-node, ranks interleaved across nodes)
  DP=8 (mixed intra/inter-node)

Recommended config:
  TP=8 (intra-node only — ranks 0-7 on node 0, 8-15 on node 1, etc.)
  DP=8 (inter-node — one rank per node participates in DP allreduce)

Launch change (torchrun):
  # Ensure consecutive rank assignment per node:
  torchrun --nnodes=8 --nproc-per-node=8 \
    --rdzv-backend=c10d --rdzv-endpoint=$MASTER:29500 \
    train.py

  # In parallelism config, ensure TP groups are:
  # [0,1,2,3,4,5,6,7], [8,9,10,11,12,13,14,15], ...
  # NOT [0,8,16,24,32,40,48,56], ...
```

**Expected Results After Fix:**

```
Projected step time:
├── Compute:          185 ms  (58.5%)
├── Communication:     96 ms  (30.4%)
│   ├── TP allreduce:  34 ms  (NVLink, ~6x faster)
│   └── DP allreduce:  62 ms  (slightly higher — larger grad sync)
├── Optimizer step:    22 ms  (7.0%)
├── Data loading:       2 ms  (with DataLoader fixes)
└── Overhead:          11 ms  (3.5%)
Total:                316 ms  (was 450 ms → 1.42x faster)

With compute/comm overlap enabled:
  Estimated overlap:   ~50 ms recoverable
  Projected total:    ~270 ms → 1.67x faster

Scaling efficiency: 45% → ~85%
Throughput: 1450 → ~2400 tokens/sec/GPU
```

## Key Principles

1. **Profile before optimizing** — never guess the bottleneck. Intuition is
   wrong more often than not at scale. Measure first, always.

2. **Compute/communication overlap is the key to scaling** — if allreduce
   runs serially after backward, you pay the full communication cost.
   Overlapping communication with the next layer's backward pass is essential.

3. **Data pipeline is the silent killer** — GPU idle time waiting for data
   does not show up as an error. It shows up as money burning. Monitor it.

4. **Diminishing returns: optimize the biggest bottleneck first** — a 2x
   improvement on a 5% contributor gives you 2.5% total speedup. A 1.3x
   improvement on a 50% contributor gives you 15% total speedup.

5. **MFU is the north star metric** — Model FLOPs Utilization measures what
   fraction of theoretical peak compute you actually use for useful work.
   Everything else (throughput, step time, scaling efficiency) derives from it.

6. **Topology awareness is non-negotiable** — placing communication-heavy
   parallelism dimensions on slow links is the #1 performance mistake in
   distributed training. TP must stay within NVLink. Always.

7. **Reproducibility** — record all profiling conditions (batch size, sequence
   length, number of warmup steps, NCCL env vars). Profiling results without
   context are useless.

## Domain Knowledge

### Hardware Bandwidth Reference

| Link Type                  | Bandwidth (per direction) | Typical Use        |
|----------------------------|---------------------------|--------------------|
| H100 NVLink (NVSwitch)     | ~450 GB/s (900 bidi)      | TP allreduce       |
| A100 NVLink (NVSwitch)     | ~300 GB/s (600 bidi)      | TP allreduce       |
| InfiniBand HDR (per port)  | ~25 GB/s (50 bidi)        | DP allreduce, PP   |
| InfiniBand NDR (per port)  | ~50 GB/s (100 bidi)       | DP allreduce, PP   |
| PCIe Gen4 x16              | ~25 GB/s (32 bidi)        | CPU↔GPU transfer   |
| PCIe Gen5 x16              | ~50 GB/s (64 bidi)        | CPU↔GPU transfer   |

Note: Multi-rail IB (e.g., 8x NDR per node) provides aggregate bandwidth,
but a single collective may not saturate all rails.

### Parallelism Strategy Tradeoffs

- **TP (Tensor Parallelism)**: Splits individual layers across GPUs. Requires
  allreduce per layer — latency-sensitive. Must stay within NVLink domain.
  Reduces per-GPU memory for activations and parameters.

- **DP (Data Parallelism)**: Each GPU has full model, different data. Requires
  allreduce of gradients once per step. Embarrassingly parallel. Bandwidth-
  sensitive but tolerant of higher latency (large messages, infrequent).

- **PP (Pipeline Parallelism)**: Splits model by layers across stages.
  Point-to-point transfers between stages. Pipeline bubble overhead =
  `(num_stages - 1) / (num_stages + num_microbatches - 1)` of step time.
  Interleaved schedules (1F1B) reduce bubble.

- **FSDP (Fully Sharded Data Parallel)**: Shards parameters, gradients, and
  optimizer states. Requires allgather before each forward and backward pass
  to reconstruct parameters. High bandwidth requirement. ZeRO Stage 3
  equivalent.

### Profiling Tools

**PyTorch Profiler:**
```python
from torch.profiler import profile, schedule, tensorboard_trace_handler

with profile(
    activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA],
    schedule=schedule(wait=1, warmup=3, active=5, repeat=1),
    on_trace_ready=tensorboard_trace_handler("./profiler_logs"),
    record_shapes=True,
    profile_memory=True,
    with_stack=True,
) as prof:
    for step, batch in enumerate(dataloader):
        train_step(batch)
        prof.step()
```

**NVIDIA Nsight Systems:**
```bash
nsys profile \
  --trace=cuda,nvtx,osrt \
  --cuda-memory-usage=true \
  --output=training_profile \
  torchrun --nproc-per-node=8 train.py
```

**Simple step-time instrumentation:**
```python
import torch
start = torch.cuda.Event(enable_timing=True)
end = torch.cuda.Event(enable_timing=True)

start.record()
# ... phase to measure ...
end.record()
torch.cuda.synchronize()
elapsed_ms = start.elapsed_time(end)
```

### Common Issues and Fixes

| Issue                          | Symptom                      | Fix                                    |
|--------------------------------|------------------------------|----------------------------------------|
| TP across nodes                | Low bandwidth efficiency     | Constrain TP to intra-node ranks       |
| No comm/compute overlap        | Comm time fully additive     | Enable DDP overlap, async allreduce    |
| Small gradient buckets         | Many small allreduces        | Increase `bucket_cap_mb` (e.g., 100)  |
| NCCL algorithm mismatch        | Suboptimal collective perf   | Set `NCCL_ALGO=Ring` or `Tree`         |
| DataLoader num_workers too low | GPU idle between steps       | Increase to 8-16, enable persistent    |
| No mixed precision             | Low Tensor Core utilization  | Enable BF16 autocast + GradScaler      |
| Excessive torch.cuda.synchronize | Pipeline stalls            | Remove unnecessary sync calls          |
| Gradient accumulation sync     | Sync on non-accumulation steps | Use `no_sync()` context manager      |
| Python GIL in data pipeline    | CPU-bound data loading       | Move preprocessing to C++/multiprocess |
| Unbalanced PP stages           | Stragglers in pipeline       | Profile per-stage time, rebalance      |

### Key Formulas

```
MFU = (tokens_per_sec × 6 × params) / (num_gpus × gpu_peak_flops)

Scaling efficiency = (throughput_N_gpus / throughput_1_gpu) / N

Allreduce time (ring) ≈ 2 × (n-1)/n × msg_size / bandwidth

Pipeline bubble fraction = (pp_stages - 1) / (pp_stages + num_microbatches - 1)

Communication/compute ratio = T_comm / T_compute
  Target: < 0.3 for good scaling
  Action needed: > 0.5
```

## Related Skills

- Use `training-job-debugger` when the job fails, hangs, or exits abnormally instead of completing slowly.
- Use `oom-rootcause-analyzer` when low throughput is driven by memory pressure, OOM, offload, or checkpointing tradeoffs.
- Use `scheduler-diagnoser` when measured slowness is actually queue wait, placement delay, or resource fragmentation.
- Use `node-health-triage` when profiler evidence suggests throttling, GPU errors, NVLink failure, or node-level degradation.
- Use `gpu-cost-attributor` when the performance work must be translated into GPU-hour savings or ROI.

## Common Mistakes

- Optimizing from intuition instead of measured step-time decomposition or traces.
- Reporting a bottleneck without separating compute, communication, data, memory, and overhead.
- Ignoring topology and allowing tensor-parallel collectives to cross slow inter-node links.
- Comparing profiles with different batch size, sequence length, warmup, or NCCL environment.
- Chasing small bottlenecks before the dominant contributor to step time.
- Promising speedups without evidence, confidence, and a verification plan.

## Quality Checklist

- [ ] Step time is decomposed with measured evidence or clearly labeled estimates.
- [ ] Bottleneck classification includes percentages and confidence.
- [ ] Communication analysis checks topology, bandwidth efficiency, stragglers, and overlap.
- [ ] Data pipeline and compute utilization are ruled in or out, not assumed.
- [ ] Recommendations include expected speedup, complexity, risk, and exact config/code changes.
- [ ] Profiling conditions and data gaps are recorded for reproducibility.
