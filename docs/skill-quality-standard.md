# Skill Quality Standard

This project treats skills as operational runbooks for AI agents, not prompt snippets.
Each `SKILL.md` must be discoverable, bounded, evidence-driven, and safe to use under
incident pressure.

## Frontmatter

Every skill uses only these fields:

```yaml
---
name: skill-name
description: Use when specific trigger conditions appear.
---
```

Description rules:

- Start with `Use when`.
- Describe trigger conditions only.
- Do not summarize the workflow or promise what the skill will do.
- Keep it short enough for agent discovery.

Good:

```yaml
description: Use when inference serving latency increases, P95/P99 regress, TTFT/TPOT changes, or SLA latency budget is at risk.
```

Bad:

```yaml
description: Use when latency increases — analyzes root cause and recommends rollback.
```

## Required Sections

Each skill must include:

- `## Overview`
- `## When to Use`
- `## Inputs`
- `## The Process (Phased Workflow)`
- `## Output Format`
- `## Examples`
- `## Key Principles`
- `## Domain Knowledge`
- `## Related Skills`
- `## Common Mistakes`
- `## Quality Checklist`

## Content Bar

A useful skill must be:

- **Trigger-specific:** Agents should know when to load it and when not to load it.
- **Bounded:** One domain and one action pattern per skill.
- **Evidence-backed:** Findings must cite logs, metrics, configs, events, or explicit assumptions.
- **Confidence-aware:** Outputs must state HIGH/MEDIUM/LOW confidence and data gaps.
- **Actionable:** Recommendations include exact changes, verification, risk, and rollback when relevant.
- **Routable:** `Related Skills` tells agents where to hand off adjacent work.
- **Pressure-safe:** `Common Mistakes` prevents common incident-time shortcuts.
- **Self-checking:** `Quality Checklist` lets the agent verify its own output before answering.

## Validation

Run the validator before submitting changes:

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_skill_quality.py
```

The validator intentionally checks structure and discovery hygiene, not domain truth. Domain
accuracy still requires expert review and realistic examples.
