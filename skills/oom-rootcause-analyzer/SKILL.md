---
name: oom-rootcause-analyzer
description: Use when GPU or CPU out-of-memory errors occur during training, inference, data loading, model startup, or optimizer steps.
---

# OOM Root Cause Analyzer

## Overview

Deep-dives into out-of-memory failures during ML training and inference. Rather than
guessing at fixes, this skill classifies the memory pressure type (activation, parameter,
optimizer state, fragmentation, external, or leak) and builds a theoretical memory budget
to pinpoint where memory is going. It then provides ranked mitigation strategies with
estimated memory savings, performance cost, and implementation complexity.

OOM is a symptom, not a diagnosis. A batch size reduction fixes activation OOM but does
nothing for optimizer state pressure. Gradient checkpointing saves activation memory but
wastes compute if your OOM is caused by fragmentation. This skill exists to ensure the
right fix is applied to the right problem.

## When to Use

Use this skill when:

- **GPU OOM during forward/backward pass** — `CUDA out of memory` errors during training
- **CPU OOM during data loading** — system memory exhaustion in DataLoader workers
- **Gradual memory growth** — memory usage increases step-over-step until OOM
- **Fragmentation OOM** — OOM errors despite nvidia-smi showing available memory
- **Pre-training memory estimation** — sizing memory for a new model/config before launch
- **Post-OOM triage** — understanding why a previously working config started failing

Do NOT use for:

- Non-memory failures (NCCL timeouts, NaN loss, slow training) — use `training-job-debugger`
- Hardware failures (ECC errors, GPU fallen off bus) — use `node-health-triage`
- Cluster scheduling or resource allocation — use `scheduler-diagnoser` or `gpu-capacity-planner`

## Inputs

### Required

1. **Error context**
   - Exact error message (full traceback preferred)
   - Triggering operation (forward pass, backward pass, optimizer step, data loading)
   - Batch/step number when OOM occurred (first step vs step N matters)

2. **Model configuration**
   - Architecture (transformer, CNN, etc.) and variant (LLaMA-7B, GPT-2, etc.)
   - Parameter count
   - Precision: fp32, fp16, bf16, or mixed
   - Layer types and counts (attention layers, FFN layers, embedding size)

3. **Training configuration**
   - Batch size (per-GPU)
   - Sequence length (for transformers)
   - Gradient accumulation steps
   - Optimizer type (Adam, AdamW, SGD, Adafactor, 8-bit Adam)
   - Distributed strategy (DDP, FSDP, DeepSpeed ZeRO stage)

4. **Hardware**
   - GPU model and memory (e.g., A100 80GB, RTX 4090 24GB)
   - Number of GPUs
   - CPU memory available

### Optional (but highly valuable)

5. **Memory usage curves**
   - GPU memory timeline: `torch.cuda.memory_allocated()` and `memory_reserved()` over steps
   - Peak memory: `torch.cuda.max_memory_allocated()`
   - nvidia-smi output at time of failure

6. **Memory profiler output**
   - PyTorch memory snapshot (`torch.cuda.memory._record_memory_history()`)
   - Activation size breakdown per layer
   - `torch.cuda.memory_stats()` output

## The Process (Phased Workflow)

### Phase 1 — OOM Type Classification

Classify the OOM into one of six categories based on error context and timing.

**Classification decision tree:**

```
OOM occurred at step 0 or 1?
├── Yes → Likely parameter/optimizer/activation memory exceeds budget
│   ├── During model.load / model.to(device) → Parameter memory
│   ├── During optimizer creation → Optimizer state memory
│   └── During first forward/backward → Activation memory
└── No → OOM at step N > 1
    ├── Memory usage constant then OOM → External process / fragmentation
    ├── Memory grows linearly step-over-step → Memory leak
    └── Memory stable but OOM on specific batch → Activation spike (variable input size)
```

**OOM type definitions:**

| Type | Description | Key Indicator |
|------|-------------|---------------|
| **Parameter memory** | Model weights don't fit in GPU | OOM during `model.to(device)` or `model.load_state_dict()` |
| **Activation memory** | Intermediate tensors during forward/backward exceed budget | OOM during forward pass, scales with batch size and sequence length |
| **Optimizer state** | Optimizer buffers (momentum, variance) exceed remaining memory | OOM during first `optimizer.step()`, Adam stores 2x params in fp32 |
| **Fragmentation** | Enough total free memory but no contiguous block large enough | OOM despite `memory_reserved - memory_allocated` showing free space |
| **External** | Other processes or CUDA context consuming GPU memory | `nvidia-smi` shows memory used by other PIDs, or unexplained baseline usage |
| **Memory leak** | Tensors not freed between steps, accumulating over time | Works for N steps then OOM; memory grows monotonically |

**Collect these signals:**

```bash
# Check for external memory consumers
nvidia-smi --query-compute-apps=pid,used_memory --format=csv

# Check CUDA context overhead (run before model load)
python -c "import torch; torch.cuda.init(); print(f'CUDA context: {torch.cuda.memory_reserved()/(1024**2):.0f}MB')"
```

```python
# Memory state at OOM (add to training loop)
print(f"Allocated: {torch.cuda.memory_allocated() / 1024**3:.2f} GB")
print(f"Reserved:  {torch.cuda.memory_reserved() / 1024**3:.2f} GB")
print(f"Peak:      {torch.cuda.max_memory_allocated() / 1024**3:.2f} GB")
```

### Phase 2 — Memory Budget Calculation

Build a theoretical memory budget and compare against actual usage.

**Component-by-component estimation:**

#### Parameters

```
param_memory = num_parameters × bytes_per_param

bytes_per_param:
  fp32 = 4 bytes
  fp16 = 2 bytes
  bf16 = 2 bytes
  int8 = 1 byte
  int4 = 0.5 bytes
```

#### Optimizer States

```
Adam / AdamW:
  optimizer_memory = num_parameters × 4 bytes (fp32 copy)
                   + num_parameters × 4 bytes (momentum, fp32)
                   + num_parameters × 4 bytes (variance, fp32)
  total = num_parameters × 12 bytes (if model is fp32)
  total = num_parameters × 12 bytes (if model is fp16 — optimizer keeps fp32 master weights + m + v)

SGD (no momentum):
  optimizer_memory = 0 (or num_parameters × 4 if using fp32 master weights)

SGD (with momentum):
  optimizer_memory = num_parameters × 4 bytes (momentum buffer)

Adafactor:
  optimizer_memory ≈ num_parameters × 4 bytes (row + column factors, no full matrix)

8-bit Adam (bitsandbytes):
  optimizer_memory = num_parameters × 2 bytes (quantized m + v)
```

#### Activations

```
Transformer activations per layer (approximate):
  activation_per_layer ≈ batch_size × seq_len × hidden_dim × bytes_per_element × k

  where k accounts for:
    - attention scores: batch × heads × seq_len × seq_len
    - intermediate FFN: batch × seq_len × 4 × hidden_dim (typical expansion)
    - layer norm inputs, residuals

Rough estimate for full model:
  total_activations ≈ num_layers × batch_size × seq_len × hidden_dim × 10 × bytes_per_element
  (the factor 10 is empirical for typical transformers — varies by architecture)
```

#### Gradients

```
gradient_memory = param_memory  (same size as parameters, same precision)
```

#### CUDA Context and Overhead

```
cuda_context = 300MB to 1GB  (depends on GPU model and driver version)
pytorch_allocator_overhead ≈ 5-15% of total allocations (fragmentation, caching)
```

**Budget summary table:**

```
| Component         | Formula                              | Estimated |
|-------------------|--------------------------------------|-----------|
| Parameters        | count × precision_bytes              |     X GB  |
| Optimizer states  | count × optimizer_factor             |     X GB  |
| Gradients         | count × precision_bytes              |     X GB  |
| Activations       | layers × batch × seq × hidden × k   |     X GB  |
| CUDA context      | fixed overhead                       |   0.5 GB  |
| ----------------------------------------Total:          XX.X GB  |
| GPU memory available                                    YY.Y GB  |
| Surplus / Deficit                                       ZZ.Z GB  |
```

**Compare theoretical vs actual:**

- If theoretical ≈ actual → budget is correct, OOM is genuine capacity issue
- If actual >> theoretical → fragmentation, leak, or external process
- If actual << theoretical → estimation is off, need profiler data

### Phase 3 — Mitigation Ranking

Rank mitigations by memory savings relative to performance and complexity cost.

| Technique | Memory Savings | Performance Cost | Complexity | Best For |
|-----------|---------------|-----------------|------------|----------|
| **Reduce batch size** | Linear with batch size (activations only) | Proportional throughput loss unless grad accum used | Trivial | Activation OOM |
| **Gradient accumulation** | Same as reducing batch size, maintains effective batch | Near-zero (extra step overhead) | Low | Activation OOM, preserving convergence |
| **Mixed precision (fp16/bf16)** | ~50% params + activations + gradients | Minimal (sometimes faster) | Low | Parameter + activation OOM |
| **Gradient checkpointing** | ~60% activation savings | ~30% compute overhead (recomputation) | Low-Medium | Activation OOM on deep models |
| **Optimizer change (Adam → SGD)** | Saves 8-12 bytes/param | May need LR tuning, slower convergence | Low | Optimizer state OOM |
| **8-bit Adam** | ~75% optimizer state savings | Minimal | Low | Optimizer state OOM |
| **DeepSpeed ZeRO Stage 1** | Optimizer states / N GPUs | Communication overhead | Medium | Multi-GPU optimizer OOM |
| **DeepSpeed ZeRO Stage 2** | + gradients / N GPUs | More communication | Medium | Multi-GPU, moderate savings |
| **DeepSpeed ZeRO Stage 3** | + parameters / N GPUs | Significant communication | High | Model doesn't fit on 1 GPU |
| **FSDP** | Similar to ZeRO Stage 3 | Similar to ZeRO Stage 3 | Medium-High | PyTorch-native alternative |
| **Tensor Parallelism** | Splits layers across GPUs | Requires fast interconnect | High | Very large layers |
| **CPU offloading** | Offloads optimizer/params to CPU | Significant throughput loss | Medium | Last resort |
| **Activation offloading** | Offloads activations to CPU | I/O bound overhead | Medium | Activation OOM with CPU headroom |

**Ranking algorithm:**

1. Identify OOM type from Phase 1
2. Filter mitigations that address that type
3. Sort by: savings magnitude (descending), then performance cost (ascending), then complexity (ascending)
4. Eliminate mitigations incompatible with current setup (e.g., ZeRO on single GPU)
5. Present top 3-5 recommendations

### Phase 4 — Configuration Recommendations

Produce specific, actionable configuration changes.

For each recommended mitigation:

1. **Exact config change** — show the code/config diff
2. **Expected memory impact** — recalculate budget with the change applied
3. **Verification command** — how to confirm it worked

**Verification protocol:**

```python
# Quick memory test — run 3 steps and check peak memory
import torch

torch.cuda.reset_peak_memory_stats()
for step in range(3):
    # ... training step ...
    pass

peak_gb = torch.cuda.max_memory_allocated() / (1024 ** 3)
print(f"Peak memory after 3 steps: {peak_gb:.2f} GB")
print(f"Available: {torch.cuda.get_device_properties(0).total_mem / (1024**3):.2f} GB")
print(f"Headroom: {torch.cuda.get_device_properties(0).total_mem / (1024**3) - peak_gb:.2f} GB")
```

Always recommend running a short test (3-10 steps) before committing to a full training
run. Memory behavior can change across steps due to dynamic shapes, caching, or lazy
initialization.

## Output Format

```markdown
## OOM Root Cause Analysis

### Classification
- **OOM Type:** [parameter | activation | optimizer_state | fragmentation | external | leak]
- **Confidence:** [high | medium | low]
- **Evidence:** [key signals that led to this classification]

### Memory Budget

| Component        | Estimated   | Actual (if available) | Gap    |
|------------------|-------------|----------------------|--------|
| Parameters       | X.X GB      | —                    | —      |
| Optimizer states | X.X GB      | —                    | —      |
| Gradients        | X.X GB      | —                    | —      |
| Activations      | X.X GB      | —                    | —      |
| CUDA context     | X.X GB      | —                    | —      |
| **Total**        | **XX.X GB** | **YY.Y GB**         | Z.Z GB |
| GPU available    | **80.0 GB** |                      |        |
| **Deficit**      | **-Z.Z GB**|                      |        |

### Ranked Mitigations

| # | Technique               | Est. Savings | Perf. Cost  | Complexity | Addresses     |
|---|-------------------------|-------------|-------------|------------|---------------|
| 1 | ...                     | X GB        | ~Y%         | Low        | activation    |
| 2 | ...                     | X GB        | ~Y%         | Medium     | activation    |
| 3 | ...                     | X GB        | ~Y%         | Low        | optimizer     |

### Recommended Configuration

[Specific config changes with code snippets]

### Verification Steps

[Commands to confirm the fix works]
```

## Examples

### Example: Activation OOM — 7B Model on A100 80GB

**Scenario:** Training a LLaMA-7B model with the following config:

```yaml
model: LLaMA-7B
parameters: 6.7B
precision: bf16
batch_size: 8  (per GPU)
seq_len: 4096
optimizer: AdamW
hardware: 1x A100 80GB
distributed: none (single GPU)
```

**Error:**

```
torch.cuda.OutOfMemoryError: CUDA out of memory. Tried to allocate 2.00 GiB.
GPU 0 has a total capacity of 79.15 GiB of which 1.24 GiB is free.
Including non-PyTorch memory, this accounts for 78.42 GiB.
```

**Phase 1 — Classification:** Activation OOM

- OOM occurs during the first forward pass (step 0)
- Batch size 8 × seq_len 4096 on a 7B model is a large activation footprint
- Parameters and optimizer alone fit, but activations push over budget

**Phase 2 — Memory Budget:**

| Component        | Estimated   | Notes                                       |
|------------------|-------------|---------------------------------------------|
| Parameters       | 13.4 GB     | 6.7B × 2 bytes (bf16)                      |
| Optimizer states | 26.8 GB     | 6.7B × 4 bytes (fp32 master) + 6.7B × 4 (m) + 6.7B × 4 (v) ≈ 3 × 8.9 GB |
| Gradients        | 13.4 GB     | Same as params (bf16)                       |
| Activations      | ~34 GB      | 32 layers × 8 batch × 4096 seq × 4096 hidden × 10 × 2 bytes |
| CUDA context     | 0.8 GB      | A100 typical                                |
| **Total**        | **~88.4 GB**|                                             |
| GPU available    | **80.0 GB** |                                             |
| **Deficit**      | **-8.4 GB** |                                             |

The deficit is driven by activation memory. Parameters + optimizer + gradients = ~54 GB,
leaving only ~26 GB for activations. The estimated ~34 GB of activations causes the OOM.

**Phase 3 — Ranked Mitigations:**

| # | Technique                    | Est. Savings | Perf. Cost | Complexity |
|---|------------------------------|-------------|------------|------------|
| 1 | Gradient checkpointing       | ~20 GB      | ~30% compute | Low      |
| 2 | Reduce batch size 8 → 4      | ~17 GB      | 50% throughput (use grad accum) | Trivial |
| 3 | Both: checkpoint + batch=4   | ~27 GB      | ~30% compute | Low      |

**Phase 4 — Recommended Configuration:**

Apply gradient checkpointing and reduce batch size to 4 with gradient accumulation of 2
(to maintain effective batch size of 8):

```python
# Enable gradient checkpointing
model.gradient_checkpointing_enable()

# Training config changes
training_args = TrainingArguments(
    per_device_train_batch_size=4,       # reduced from 8
    gradient_accumulation_steps=2,        # added to maintain effective batch=8
    bf16=True,
    gradient_checkpointing=True,
    # ... other args unchanged
)
```

**Revised memory estimate:**

| Component        | Before      | After       |
|------------------|-------------|-------------|
| Parameters       | 13.4 GB     | 13.4 GB     |
| Optimizer states | 26.8 GB     | 26.8 GB     |
| Gradients        | 13.4 GB     | 13.4 GB     |
| Activations      | ~34 GB      | ~7 GB       |
| CUDA context     | 0.8 GB      | 0.8 GB      |
| **Total**        | **~88.4 GB**| **~61.4 GB**|
| Headroom         | -8.4 GB     | **+18.6 GB**|

Activation savings: batch halved (÷2) and gradient checkpointing (~60% reduction on
remainder) → 34 × 0.5 × 0.4 ≈ 7 GB.

**Verification:**

```python
import torch
torch.cuda.reset_peak_memory_stats()

# Run 3 training steps with new config
for step in range(3):
    outputs = model(**batch)
    loss = outputs.loss
    loss.backward()
    if (step + 1) % 2 == 0:
        optimizer.step()
        optimizer.zero_grad()

peak = torch.cuda.max_memory_allocated() / (1024 ** 3)
print(f"Peak memory: {peak:.2f} GB / 80.0 GB")
# Expected: ~55-62 GB
```

## Key Principles

1. **OOM is a symptom — classify before fixing.** A batch size reduction doesn't help if
   optimizer states are the bottleneck. Gradient checkpointing is wasted compute if the
   problem is fragmentation.

2. **Memory budget calculation is the diagnostic foundation.** Without knowing where
   memory goes, you're guessing. Build the budget, compare to reality, find the gap.

3. **Optimizer state is the overlooked memory hog.** Adam/AdamW stores momentum and
   variance in fp32 regardless of model precision. For a bf16 model, optimizer states
   consume 3× the parameter memory (master weights + m + v, all fp32).

4. **Fragmentation is real.** PyTorch's caching allocator reserves memory in blocks. A
   request for a large contiguous allocation can fail even when total free memory is
   sufficient. Check `memory_reserved() - memory_allocated()` to detect this.

5. **Peak memory is what matters.** `torch.cuda.max_memory_allocated()` captures the
   high-water mark. Average memory usage is irrelevant to OOM.

6. **Always verify with a short test run.** Apply the fix, run 3-10 steps, check peak
   memory. Do not commit to a multi-day training run based on theoretical estimates alone.

7. **Combine mitigations carefully.** Some techniques interact: mixed precision + gradient
   checkpointing is fine; ZeRO Stage 3 + FSDP is not. Verify compatibility.

8. **Memory grows during training in non-obvious ways.** Gradient scaling buffers, learning
   rate scheduler state, logging tensors, and evaluation caches all add up. Test with the
   full training loop, not just forward/backward.

## Domain Knowledge

### GPU Memory Basics

- **A100 80GB / H100 80GB** — Same memory capacity, different bandwidth (2 TB/s vs 3.35 TB/s).
  Memory optimization strategies are the same; H100 is more tolerant of recomputation overhead.
- **CUDA context** — 300MB to 1GB depending on GPU model and driver version. This is
  consumed before any model code runs. Account for it in budgets.
- **ECC memory** — Some GPUs reserve ~5% for ECC. An "80GB" GPU may report ~79.15 GB usable.

### PyTorch Memory Management

- **`torch.cuda.memory_allocated()`** — Bytes currently occupied by tensors. This is
  "real" usage.
- **`torch.cuda.memory_reserved()`** — Bytes held by the caching allocator. Includes
  `memory_allocated()` plus cached free blocks. This is what nvidia-smi reports for the process.
- **`memory_reserved() - memory_allocated()`** — Cached but unused memory. High values
  here indicate fragmentation.
- **`torch.cuda.max_memory_allocated()`** — Peak `memory_allocated()` since last reset.
  This is the number that determines if you OOM.
- **`torch.cuda.empty_cache()`** — Releases cached memory back to CUDA. Does NOT free
  tensors. Useful to reduce fragmentation, not to reduce actual usage.
- **`torch.cuda.memory._record_memory_history()`** — Records allocation/deallocation
  events for detailed profiling. Use with `torch.cuda.memory._dump_snapshot()`.

### Activation Memory

- **Scales with:** `batch_size × seq_len × hidden_dim × num_layers × precision`
- For attention: additional `batch_size × num_heads × seq_len × seq_len` for attention
  scores (quadratic in sequence length)
- **Flash Attention** reduces activation memory for attention from O(seq²) to O(seq) by
  not materializing the full attention matrix
- **Gradient checkpointing** stores only layer boundaries during forward, recomputes
  intermediates during backward. Saves ~60% of activation memory at ~30% compute cost.

### Optimizer States

- **Adam/AdamW** — Stores per-parameter: fp32 master weights (if mixed precision) +
  fp32 momentum (m) + fp32 variance (v). Total: 12 bytes/param when model is fp16/bf16.
- **SGD** — No per-parameter state (without momentum) or 4 bytes/param (with momentum).
- **Adafactor** — Factored second moment: ~4 bytes/param instead of Adam's 8 bytes/param
  for m+v, but still needs master weights.
- **8-bit Adam (bitsandbytes)** — Quantizes m and v to int8: ~2 bytes/param for states.
- **LOMO / Adalomo** — Fuses optimizer step with backward, near-zero optimizer memory.

### Distributed Memory Strategies

- **DDP (DistributedDataParallel)** — Full model replica on each GPU. No memory savings
  for model/optimizer; only data parallelism.
- **ZeRO Stage 1** — Partitions optimizer states across GPUs. Each GPU holds 1/N of
  optimizer memory. Communication: all-gather for optimizer step.
- **ZeRO Stage 2** — Adds gradient partitioning. Each GPU holds 1/N of gradients +
  optimizer states.
- **ZeRO Stage 3** — Adds parameter partitioning. Each GPU holds 1/N of everything.
  Highest communication cost but enables models that don't fit on a single GPU.
- **FSDP** — PyTorch-native implementation similar to ZeRO Stage 3. Shards parameters,
  gradients, and optimizer states.
- **Tensor Parallelism (TP)** — Splits individual layers across GPUs. Requires fast
  interconnect (NVLink). Reduces per-GPU parameter and activation memory.
- **Pipeline Parallelism (PP)** — Splits model layers across GPUs sequentially. Reduces
  per-GPU parameter memory but introduces pipeline bubbles.

### Common Memory Leak Patterns

```python
# BAD: Accumulating tensors in a list
losses = []
for batch in dataloader:
    loss = model(batch).loss
    losses.append(loss)  # Holds full computation graph!

# GOOD: Detach before storing
losses = []
for batch in dataloader:
    loss = model(batch).loss
    losses.append(loss.detach().item())  # Scalar, no graph

# BAD: Not clearing gradients properly
# (rarely an issue with optimizer.zero_grad() but can happen with manual grad management)

# BAD: Logging tensors to TensorBoard without detaching
writer.add_scalar("loss", loss)  # May hold graph reference depending on version

# GOOD:
writer.add_scalar("loss", loss.detach().item())
```

### Quick Diagnostic Commands

```bash
# Watch GPU memory in real-time
watch -n 0.5 nvidia-smi

# Check which processes use GPU memory
nvidia-smi --query-compute-apps=pid,process_name,used_gpu_memory --format=csv

# PyTorch memory summary
python -c "
import torch
torch.cuda.init()
print(torch.cuda.memory_summary())
"
```

```python
# Add to training loop for per-step memory tracking
import torch

def log_memory(step):
    allocated = torch.cuda.memory_allocated() / (1024 ** 3)
    reserved = torch.cuda.memory_reserved() / (1024 ** 3)
    peak = torch.cuda.max_memory_allocated() / (1024 ** 3)
    frag = reserved - allocated
    print(f"Step {step}: alloc={allocated:.2f}GB reserved={reserved:.2f}GB "
          f"peak={peak:.2f}GB frag={frag:.2f}GB")
```

### Memory Estimation Quick Reference

| Model Size | Params (bf16) | Adam States (fp32) | Gradients (bf16) | Min GPU (no activations) |
|-----------|---------------|-------------------|------------------|--------------------------|
| 1.3B      | 2.6 GB        | 15.6 GB           | 2.6 GB           | ~21 GB                   |
| 7B        | 14 GB         | 84 GB             | 14 GB            | ~112 GB (needs ZeRO)     |
| 13B       | 26 GB         | 156 GB            | 26 GB            | ~208 GB (needs ZeRO)     |
| 70B       | 140 GB        | 840 GB            | 140 GB           | ~1120 GB (needs ZeRO)    |

Note: Adam states = 3 × param_count × 4 bytes (master weights + m + v in fp32). For
inference only (no optimizer, no gradients), memory ≈ parameter size + activations + context.

## Related Skills

- Use `training-job-debugger` when the failure category is unclear or OOM is only one of several possible causes.
- Use `distributed-training-profiler` when memory workarounds reduce OOM risk but create throughput or scaling regressions.
- Use `serving-incident-triage` when inference OOM is causing customer-visible errors or availability loss.
- Use `latency-regression-analyzer` when memory or KV cache changes create latency regression without hard OOM.
- Use `gpu-capacity-planner` when the correct answer may be larger GPUs, more nodes, or quota changes.

## Common Mistakes

- Applying batch-size reduction to every OOM without classifying parameter, activation, optimizer, fragmentation, external, or leak pressure.
- Ignoring optimizer state memory, especially Adam/AdamW fp32 master weights and moments.
- Trusting `nvidia-smi` alone instead of PyTorch allocated, reserved, and peak memory evidence.
- Calling fragmentation a root cause without allocator statistics or memory snapshot support.
- Recommending offload or ZeRO/FSDP before simpler low-risk changes are evaluated.
- Failing to verify the fix with a short run and peak memory measurement.

## Quality Checklist

- [ ] OOM type is classified with evidence and confidence.
- [ ] Memory budget separates parameters, gradients, optimizer states, activations, context, fragmentation, and external usage.
- [ ] Ranked mitigations include estimated memory savings, performance cost, complexity, and compatibility notes.
- [ ] Recommended config changes are exact and include verification commands or snippets.
- [ ] Short-run validation checks peak memory and sustained step behavior.
- [ ] Remaining uncertainty and missing profiler data are stated explicitly.
