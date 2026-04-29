import subprocess
import unittest
import re
from tempfile import TemporaryDirectory
from pathlib import Path

from scripts.validate_skills import validate_skill


ROOT = Path(__file__).resolve().parents[1]


VALID_SKILL = """---
name: sample-skill
description: Use when sample incidents appear.
---

# Sample Skill

## Overview

Sample overview.

## When to Use

- Sample trigger.

**Do NOT use for:**
- Other triggers.

## Inputs

- Logs.

## The Process (Phased Workflow)

### Phase 1

Collect evidence and assign confidence.

## Output Format

Include evidence and confidence.

## Examples

Example.

## Key Principles

- Always preserve evidence.

## Domain Knowledge

Domain notes.

## Related Skills

- Use `other-skill` when adjacent work appears.

## Common Mistakes

- Guessing without evidence.

## Quality Checklist

- [ ] Evidence and confidence are present.
"""


class SkillQualityValidationTest(unittest.TestCase):
    def test_public_release_layout_excludes_development_artifacts(self):
        forbidden_paths = [
            ROOT / "prompt0417.md",
            ROOT / "docs" / "superpowers",
        ]
        for path in forbidden_paths:
            self.assertFalse(path.exists(), f"development-only artifact should not be published: {path.relative_to(ROOT)}")

        public_markdown = [path for path in ROOT.rglob("*.md") if ".git" not in path.parts]
        forbidden_terms = ["prompt0417", "docs/superpowers", "superpowers/specs", "superpowers/plans"]
        for path in public_markdown:
            text = path.read_text(encoding="utf-8")
            for term in forbidden_terms:
                self.assertNotIn(term, text, f"{path.relative_to(ROOT)} still references {term}")

    def test_public_markdown_links_point_to_existing_files(self):
        public_markdown = [path for path in ROOT.rglob("*.md") if ".git" not in path.parts]
        link_pattern = r"\[[^\]]+\]\(([^)#][^)]+)\)"
        for path in public_markdown:
            text = path.read_text(encoding="utf-8")
            for target in re.findall(link_pattern, text):
                if "://" in target or target.startswith("mailto:"):
                    continue
                target_path = (path.parent / target).resolve()
                self.assertTrue(
                    target_path.exists(),
                    f"{path.relative_to(ROOT)} links to missing file: {target}",
                )

    def test_public_release_has_github_basics(self):
        required_paths = [
            ROOT / "README.md",
            ROOT / "README_zh.md",
            ROOT / "LICENSE",
            ROOT / "CONTRIBUTING.md",
            ROOT / "docs" / "roadmap.md",
            ROOT / "docs" / "skill-quality-standard.md",
            ROOT / "scripts" / "validate_skills.py",
        ]
        for path in required_paths:
            self.assertTrue(path.exists(), f"missing public release file: {path.relative_to(ROOT)}")

    def test_install_docs_avoid_nested_skills_directory(self):
        readmes = [ROOT / "README.md", ROOT / "README_zh.md"]
        unsafe_patterns = ["cp -r skills/ /path/to", "cp -r skills/ ~/.config"]
        for path in readmes:
            text = path.read_text(encoding="utf-8")
            for pattern in unsafe_patterns:
                self.assertNotIn(pattern, text, f"{path.relative_to(ROOT)} uses unsafe copy pattern: {pattern}")
            self.assertIn("cp -r skills/*", text, f"{path.relative_to(ROOT)} should copy skill children, not the skills directory itself")

    def test_existing_skills_meet_quality_standard(self):
        result = subprocess.run(
            ["python3", "scripts/validate_skills.py"],
            cwd=ROOT,
            text=True,
            capture_output=True,
        )

        self.assertEqual(
            result.returncode,
            0,
            msg=f"validator failed\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )

    def test_rejects_unknown_related_skill_references(self):
        text = VALID_SKILL.replace("`other-skill`", "`missing-skill`")

        errors = self._validate_text(text, known_skill_names={"sample-skill", "other-skill"})

        self.assertIn("unknown skill reference: missing-skill", errors)

    def test_rejects_unknown_when_to_use_skill_references(self):
        text = VALID_SKILL.replace(
            "- Other triggers.",
            "- Other triggers — use `missing-skill`.",
        )

        errors = self._validate_text(text, known_skill_names={"sample-skill", "other-skill"})

        self.assertIn("unknown skill reference: missing-skill", errors)

    def test_rejects_unknown_bold_when_to_use_skill_references(self):
        text = VALID_SKILL.replace(
            "- Other triggers.",
            "- Other triggers — use **missing-skill**.",
        )

        errors = self._validate_text(text, known_skill_names={"sample-skill", "other-skill"})

        self.assertIn("unknown skill reference: missing-skill", errors)

    def test_requires_non_use_guidance_inside_when_to_use(self):
        text = VALID_SKILL.replace(
            "**Do NOT use for:**\n- Other triggers.\n\n",
            "",
        ).replace(
            "## Common Mistakes\n\n- Guessing without evidence.",
            "## Common Mistakes\n\n- Do not guess without evidence.",
        )

        errors = self._validate_text(text)

        self.assertIn("When to Use section must include non-use guidance", errors)

    def test_requires_evidence_and_confidence_outside_quality_checklist(self):
        text = VALID_SKILL.replace(
            "Collect evidence and assign confidence.",
            "Collect logs and write a report.",
        ).replace(
            "Include evidence and confidence.",
            "Include a report.",
        ).replace(
            "- Always preserve evidence.",
            "- Always preserve context.",
        ).replace(
            "- Guessing without evidence.",
            "- Guessing from symptoms.",
        )

        errors = self._validate_text(text)

        self.assertIn("skill must require confidence or uncertainty reporting outside Quality Checklist", errors)
        self.assertIn("skill must require evidence-backed findings outside Quality Checklist", errors)

    def _validate_text(self, text, known_skill_names=None):
        with TemporaryDirectory() as tmpdir:
            skill_dir = Path(tmpdir) / "sample-skill"
            skill_dir.mkdir()
            skill_path = skill_dir / "SKILL.md"
            skill_path.write_text(text, encoding="utf-8")
            return validate_skill(
                skill_path,
                known_skill_names=known_skill_names or {"sample-skill", "other-skill"},
            )


if __name__ == "__main__":
    unittest.main()
