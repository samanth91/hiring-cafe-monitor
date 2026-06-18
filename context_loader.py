"""Load resume tailoring context from markdown."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ResumeContext:
    achievement_bullets: list[str] = field(default_factory=list)
    ic_summary: str = ""
    manager_summary: str = ""
    gcp_summary: str = ""


def load_resume_context(path: Path | None = None) -> ResumeContext:
    context_path = path or Path(__file__).parent / "context" / "resume_tailoring_context.md"
    if not context_path.exists():
        return ResumeContext()

    text = context_path.read_text()
    achievements = _extract_section_list(text, "Achievement Bullets")
    themes = _extract_summary_themes(text)

    return ResumeContext(
        achievement_bullets=achievements,
        ic_summary=themes.get("ic", ""),
        manager_summary=themes.get("manager", ""),
        gcp_summary=themes.get("gcp", ""),
    )


def _extract_section_list(text: str, heading: str) -> list[str]:
    pattern = rf"## {re.escape(heading)}\s*\n(.*?)(?=\n## |\Z)"
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        return []
    items = []
    for line in match.group(1).splitlines():
        line = line.strip()
        if line.startswith("- "):
            items.append(line[2:].strip())
    return items


def _extract_summary_themes(text: str) -> dict[str, str]:
    pattern = r"## Summary Themes\s*\n(.*?)(?=\n## |\Z)"
    match = re.search(pattern, text, re.DOTALL)
    if not match:
        return {}

    block = match.group(1)
    themes: dict[str, str] = {}
    current_key = ""
    current_lines: list[str] = []

    for line in block.splitlines():
        if line.startswith("### "):
            if current_key and current_lines:
                themes[current_key] = " ".join(current_lines).strip()
            heading = line[4:].strip().lower()
            if "manager" in heading or "lead" in heading or "director" in heading:
                current_key = "manager"
            elif "gcp" in heading or "ai-ml" in heading:
                current_key = "gcp"
            else:
                current_key = "ic"
            current_lines = []
        elif line.strip() and current_key:
            current_lines.append(line.strip())

    if current_key and current_lines:
        themes[current_key] = " ".join(current_lines).strip()

    return themes