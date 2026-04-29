# Contributing

Contributions should make this skill library more useful, safer, and easier for
AI infrastructure practitioners to adopt.

## What to Contribute

- Improve an existing skill with clearer triggers, better examples, or stronger domain accuracy.
- Add realistic evidence-backed examples from training, serving, cluster, cost, or governance workflows.
- Add a new skill only when it has a distinct trigger, bounded scope, and does not overlap an existing skill.
- Improve validation, documentation, or installation guidance.

## Skill Quality Bar

Every skill must follow `docs/skill-quality-standard.md`.

Required properties:

- Trigger-only `description` starting with `Use when`.
- Explicit when-not-to-use guidance.
- Structured inputs and phased workflow.
- Evidence-backed output format with confidence or uncertainty reporting.
- At least one realistic example.
- Related-skill routing using existing skill names.
- Common mistakes and a quality checklist.

## Adding or Editing a Skill

1. Pick a lowercase hyphenated name, for example `checkpoint-recovery-advisor`.
2. Create or edit `skills/<skill-name>/SKILL.md`.
3. Keep the scope to one domain and one action pattern.
4. Link only to skills that exist in this repository.
5. Run validation before opening a PR.

## Validation

Run:

```bash
python3 scripts/validate_skills.py
python3 -m unittest tests/test_skill_quality.py
```

Both commands must pass before a change is ready for review.

## Pull Request Checklist

- [ ] The change is useful to AI infrastructure operators or platform engineers.
- [ ] Skill descriptions are trigger-only and do not summarize workflow.
- [ ] Related skill links reference real skills in `skills/`.
- [ ] Examples are realistic and do not include secrets or proprietary data.
- [ ] Validation and tests pass.
