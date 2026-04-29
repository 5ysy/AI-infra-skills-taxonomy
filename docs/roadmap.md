# Roadmap

This roadmap keeps public expansion guidance separate from development notes. It is not a
promise to implement every item; it documents the intended shape of the skill library so
contributors can avoid overlap.

## Current Release

The first public release includes 12 high-priority skills:

- `gpu-capacity-planner`
- `scheduler-diagnoser`
- `node-health-triage`
- `training-job-debugger`
- `oom-rootcause-analyzer`
- `distributed-training-profiler`
- `serving-incident-triage`
- `latency-regression-analyzer`
- `autoscaling-reviewer`
- `ai-infra-oncall-copilot`
- `gpu-cost-attributor`
- `access-policy-reviewer`

## Wave 2 Candidates

Prioritize skills that are frequent, operationally painful, and clearly bounded:

- `checkpoint-recovery-advisor`: recover or restart failed training from checkpoints safely.
- `binpacking-optimizer`: improve GPU placement and reduce fragmentation.
- `dataset-pipeline-debugger`: debug data freshness, schema, corruption, and throughput issues.
- `model-registry-governor`: review model artifact lifecycle, promotion, and rollback policy.
- `incident-rootcause-writer`: convert incident evidence into clear postmortem root cause drafts.
- `slo-burnrate-reviewer`: assess AI infra SLO burn and alert quality.
- `idle-resource-reclaimer`: identify and reclaim idle GPU allocations and stale sessions.
- `secret-handling-checker`: review secret storage, exposure, and rotation risks.
- `job-template-generator`: produce safe training or inference job templates from constraints.
- `deployment-readiness-checker`: check serving deployments before rollout.
- `eval-regression-analyzer`: investigate benchmark or evaluation score regressions.
- `data-access-boundary-reviewer`: review dataset and feature-store tenant boundaries.
- `checkpoint-storage-planner`: plan checkpoint storage, retention, and cost controls.

## Wave 3 Themes

- Complete coverage for the 12 taxonomy categories in the README.
- Add example-driven docs for representative incidents and reviews.
- Add a machine-readable skill registry with domain, action pattern, maturity, inputs, outputs, and related skills.
- Add stronger validation for registry consistency and broken links.
- Add pressure-test scenarios for skill behavior under ambiguous or incomplete evidence.

## Contribution Rule

New skills should be accepted only when they have a clear trigger, a bounded workflow,
realistic examples, and routing guidance to existing skills. See `docs/skill-quality-standard.md`.
