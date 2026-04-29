#!/usr/bin/env python3
"""Validate AI infrastructure skills against the project quality standard."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILLS_DIR = ROOT / "skills"

REQUIRED_SECTIONS = [
    "Overview",
    "When to Use",
    "Inputs",
    "The Process",
    "Output Format",
    "Examples",
    "Key Principles",
    "Domain Knowledge",
    "Related Skills",
    "Common Mistakes",
    "Quality Checklist",
]

PROCESS_WORDS = (
    "analyze",
    "analyzes",
    "assess",
    "assesses",
    "audit",
    "audits",
    "classify",
    "classifies",
    "debug",
    "debugs",
    "diagnose",
    "diagnoses",
    "identify",
    "identifies",
    "optimize",
    "optimizes",
    "provide",
    "provides",
    "recommend",
    "recommends",
    "review",
    "reviews",
    "triage",
    "triages",
)


@dataclass
class Skill:
    path: Path
    text: str
    frontmatter: dict[str, str]

    @property
    def name(self) -> str:
        return self.frontmatter.get("name", "")

    @property
    def description(self) -> str:
        return self.frontmatter.get("description", "")


def parse_frontmatter(path: Path, text: str) -> tuple[dict[str, str], list[str]]:
    errors: list[str] = []
    if not text.startswith("---\n"):
        return {}, ["missing YAML frontmatter"]

    end = text.find("\n---", 4)
    if end == -1:
        return {}, ["frontmatter is not closed"]

    raw = text[4:end].strip().splitlines()
    parsed: dict[str, str] = {}
    for line in raw:
        if not line.strip():
            continue
        if ":" not in line:
            errors.append(f"invalid frontmatter line: {line}")
            continue
        key, value = line.split(":", 1)
        parsed[key.strip()] = value.strip().strip('"')

    if "name" not in parsed:
        errors.append("frontmatter missing name")
    if "description" not in parsed:
        errors.append("frontmatter missing description")
    if set(parsed) - {"name", "description"}:
        extras = ", ".join(sorted(set(parsed) - {"name", "description"}))
        errors.append(f"frontmatter has unsupported fields: {extras}")

    return parsed, errors


def has_section(text: str, section: str) -> bool:
    return re.search(rf"^##\s+{re.escape(section)}(?:\s|$)", text, re.MULTILINE) is not None


def section_text(text: str, section: str) -> str:
    match = re.search(rf"^##\s+{re.escape(section)}(?:\s.*)?$", text, re.MULTILINE)
    if not match:
        return ""

    next_match = re.search(r"^##\s+", text[match.end() :], re.MULTILINE)
    if not next_match:
        return text[match.end() :]
    return text[match.end() : match.end() + next_match.start()]


def validate_description(skill: Skill) -> list[str]:
    errors: list[str] = []
    description = skill.description

    if not description.startswith("Use when "):
        errors.append("description must start with 'Use when '")
    if len(description) > 500:
        errors.append("description must be 500 characters or fewer")
    if "—" in description or " - " in description or ";" in description:
        errors.append("description must not summarize workflow after punctuation")

    lower_description = description.lower()
    for word in PROCESS_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", lower_description):
            errors.append(f"description must be trigger-only; remove process word '{word}'")
            break

    return errors


def known_skill_names(skill_paths: list[Path]) -> set[str]:
    return {path.parent.name for path in skill_paths}


def validate_skill(path: Path, known_skill_names: set[str] | None = None) -> list[str]:
    text = path.read_text(encoding="utf-8")
    frontmatter, errors = parse_frontmatter(path, text)
    skill = Skill(path=path, text=text, frontmatter=frontmatter)
    when_to_use = section_text(text, "When to Use")
    body_without_quality_checklist = text.replace(section_text(text, "Quality Checklist"), "")

    expected_name = path.parent.name
    if skill.name and skill.name != expected_name:
        errors.append(f"frontmatter name '{skill.name}' must match directory '{expected_name}'")
    if skill.name and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", skill.name):
        errors.append("name must use lowercase letters, numbers, and hyphens only")

    if skill.description:
        errors.extend(validate_description(skill))

    for section in REQUIRED_SECTIONS:
        if not has_section(text, section):
            errors.append(f"missing required section: ## {section}")

    if not re.search(r"do not use|don't use|when not to use|not for", when_to_use, re.IGNORECASE):
        errors.append("When to Use section must include non-use guidance")
    if not re.search(r"must|always|never|required|do not", body_without_quality_checklist, re.IGNORECASE):
        errors.append("skill must include explicit operational constraints")
    if not re.search(r"confidence|uncertainty", body_without_quality_checklist, re.IGNORECASE):
        errors.append("skill must require confidence or uncertainty reporting outside Quality Checklist")
    if not re.search(r"evidence", body_without_quality_checklist, re.IGNORECASE):
        errors.append("skill must require evidence-backed findings outside Quality Checklist")

    if known_skill_names is not None:
        routing_sections = when_to_use + "\n" + section_text(text, "Related Skills")
        referenced_skills = set(re.findall(r"`([a-z0-9]+(?:-[a-z0-9]+)*)`", routing_sections))
        referenced_skills.update(re.findall(r"\*\*([a-z0-9]+(?:-[a-z0-9]+)*)\*\*", routing_sections))
        for referenced_skill in sorted(referenced_skills - known_skill_names):
            errors.append(f"unknown skill reference: {referenced_skill}")

    return errors


def main() -> int:
    skill_paths = sorted(SKILLS_DIR.glob("*/SKILL.md"))
    if not skill_paths:
        print("No skills found", file=sys.stderr)
        return 1

    skill_names = known_skill_names(skill_paths)
    failures: dict[Path, list[str]] = {}
    for path in skill_paths:
        errors = validate_skill(path, known_skill_names=skill_names)
        if errors:
            failures[path] = errors

    if failures:
        print("Skill validation failed:")
        for path, errors in failures.items():
            print(f"\n{path.relative_to(ROOT)}")
            for error in errors:
                print(f"  - {error}")
        return 1

    print(f"Validated {len(skill_paths)} skills.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
