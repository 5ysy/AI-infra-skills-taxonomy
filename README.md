**English** | [中文](README_zh.md)

# AI Infrastructure Skills Taxonomy

A curated library of AI infrastructure operations skills for AI coding agents (OpenCode, Claude Code). Each skill is a self-contained SKILL.md file that can be loaded and executed by an agent to assist with specific AI infra operational tasks.

## Why Skills, Not One Big Copilot?

AI infrastructure operations span many domains — GPU capacity, cluster scheduling, training reliability, inference serving, SRE, cost optimization, and security. A monolithic "AI infra copilot" fails because:

- Trigger conditions are ambiguous
- Output quality is inconsistent across domains
- Context is too broad for reliable reasoning
- Expert workflows cannot be standardized

Instead, this taxonomy decomposes AI infra operations into **discrete, well-bounded skills** organized by **domain + action type**. Each skill has clear inputs, structured workflows, and standardized outputs.

## Taxonomy Overview (12 Categories)

| # | Category | Description |
|---|----------|-------------|
| 1 | Capacity & Fleet Management | GPU/CPU/storage resource pools — supply, allocation, forecasting |
| 2 | Cluster & Scheduler Operations | K8s/Slurm/Ray/Volcano scheduler health and policies |
| 3 | Training Runtime & Job Reliability | Training job start, completion, and failure handling |
| 4 | Distributed Training & Performance | Speed, scalability, communication optimization |
| 5 | Data Pipeline & Dataset Infra | ETL, data freshness, schema changes, quality |
| 6 | Model Artifact & Registry Operations | Model/checkpoint/image lifecycle management |
| 7 | Inference Serving & Online Reliability | Latency, throughput, availability, autoscaling |
| 8 | Observability, Incident & SRE | Monitoring, alerting, on-call, postmortems, SLOs |
| 9 | Cost, Efficiency & Resource Optimization | Cost attribution, idle reclamation, efficiency |
| 10 | Security, Governance & Platform Enablement | RBAC, secrets, tenant isolation, compliance |
| 11 | Developer Experience & Self-Service Platform | Job templates, onboarding, config linting |
| 12 | Evaluation / Benchmark Infra | Benchmark stability, eval regression, reproducibility |

## First Batch: 12 Priority Skills

These 12 skills are intended to cover many common AI infra operations:

### Cluster & Capacity

| Skill | Pattern | Description |
|-------|---------|-------------|
| [gpu-capacity-planner](skills/gpu-capacity-planner/SKILL.md) | planner | GPU fleet expansion/contraction decisions and capacity forecasting |
| [scheduler-diagnoser](skills/scheduler-diagnoser/SKILL.md) | diagnoser | Diagnose pending jobs, scheduling anomalies, queue backlogs |
| [node-health-triage](skills/node-health-triage/SKILL.md) | diagnoser | Triage GPU node hardware alerts, ECC/Xid errors, driver issues |

### Training

| Skill | Pattern | Description |
|-------|---------|-------------|
| [training-job-debugger](skills/training-job-debugger/SKILL.md) | diagnoser | Debug training job failures, hangs, and abnormal exits |
| [oom-rootcause-analyzer](skills/oom-rootcause-analyzer/SKILL.md) | diagnoser | Deep-dive GPU/CPU OOM — classify type and rank mitigations |
| [distributed-training-profiler](skills/distributed-training-profiler/SKILL.md) | optimizer | Profile distributed training bottlenecks and optimize throughput |

### Inference

| Skill | Pattern | Description |
|-------|---------|-------------|
| [serving-incident-triage](skills/serving-incident-triage/SKILL.md) | diagnoser | First-responder triage for inference serving incidents |
| [latency-regression-analyzer](skills/latency-regression-analyzer/SKILL.md) | diagnoser | Localize inference latency regressions and recommend fix/rollback |
| [autoscaling-reviewer](skills/autoscaling-reviewer/SKILL.md) | reviewer | Review and tune inference autoscaling policies |

### SRE / Cost / Governance

| Skill | Pattern | Description |
|-------|---------|-------------|
| [ai-infra-oncall-copilot](skills/ai-infra-oncall-copilot/SKILL.md) | diagnoser | On-call companion for alert handling and incident triage |
| [gpu-cost-attributor](skills/gpu-cost-attributor/SKILL.md) | reporter | Attribute GPU costs to teams/projects, identify waste |
| [access-policy-reviewer](skills/access-policy-reviewer/SKILL.md) | reviewer | Audit RBAC and access policies for security compliance |

## Action Patterns

All skills follow one of 6 reusable action patterns:

| Pattern | Purpose |
|---------|---------|
| `diagnoser` | Root-cause analysis for failures |
| `reviewer` | Assess if config/plan is sound |
| `planner` | Resource planning & allocation |
| `optimizer` | Performance/cost optimization |
| `reporter` | Summaries, postmortems, reports |
| `checker` | Go-live/change/troubleshooting checklists |

## Skill Quality Standard

This repository follows a Superpowers-style quality bar for skills:

- Frontmatter descriptions are trigger-only and start with `Use when`.
- Every skill includes when-not-to-use guidance, structured inputs, a phased workflow, output format, realistic examples, related-skill routing, common mistakes, and a quality checklist.
- Findings and recommendations must be evidence-backed and confidence-rated.
- Adjacent work must route to a related skill instead of expanding a skill beyond its scope.

Run the validator before contributing:

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_skill_quality.py
```

See [Skill Quality Standard](docs/skill-quality-standard.md) for the full rules.

## Usage

### OpenCode

Copy the skill directories into your project or agent configuration:

```bash
# Copy all skills to your project
mkdir -p /path/to/your/project/.agents/skills/
cp -r skills/* /path/to/your/project/.agents/skills/

# Or copy specific skills
mkdir -p ~/.config/opencode/skills/
cp -r skills/training-job-debugger/ ~/.config/opencode/skills/
```

### Project-Local Agent Skills

For agents that discover project-local skills, copy the skill directories into the
agent-specific skills directory used by your tool. For example:

```bash
mkdir -p /path/to/your/project/.agents/skills/
cp -r skills/* /path/to/your/project/.agents/skills/
```

Skills are auto-discovered by the agent and activated when the trigger conditions in the `description` field match the user's request.

### Manual Loading

You can also reference a skill directly in a conversation:

```
Use the training-job-debugger skill to analyze this job failure: [paste logs]
```

## Directory Structure

```
AI-infra-skills-taxonomy/
  README.md                              # This file
  README_zh.md                           # Chinese README
  CONTRIBUTING.md                        # Contribution guide
  LICENSE                                # MIT license
  docs/
    roadmap.md                            # Public expansion roadmap
    skill-quality-standard.md            # Skill authoring and quality bar
  scripts/
    validate_skills.py                   # Skill quality validator
  tests/
    test_skill_quality.py                # Validator and release-layout tests
  skills/
    gpu-capacity-planner/SKILL.md
    scheduler-diagnoser/SKILL.md
    node-health-triage/SKILL.md
    training-job-debugger/SKILL.md
    oom-rootcause-analyzer/SKILL.md
    distributed-training-profiler/SKILL.md
    serving-incident-triage/SKILL.md
    latency-regression-analyzer/SKILL.md
    autoscaling-reviewer/SKILL.md
    ai-infra-oncall-copilot/SKILL.md
    gpu-cost-attributor/SKILL.md
    access-policy-reviewer/SKILL.md
```

## Future Expansion

- **Wave 2 (~13 skills):** checkpoint-recovery-advisor, binpacking-optimizer, dataset-pipeline-debugger, model-registry-governor, incident-rootcause-writer, slo-burnrate-reviewer, idle-resource-reclaimer, and more
- **Wave 3 (~40 skills):** Complete the full ~65 skill taxonomy
- See [Roadmap](docs/roadmap.md) for public expansion guidance
- Add a machine-readable skill registry and more example-driven usage docs after the initial public release
