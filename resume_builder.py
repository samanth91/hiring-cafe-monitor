"""Generate job-tailored RenderCV resumes from a base YAML template."""

from __future__ import annotations

import copy
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ats_optimizer import ATSAnalysis, tailor_cv_for_ats
from context_loader import ResumeContext, load_resume_context
from job_details import fetch_job_details


@dataclass
class ResumeBuildResult:
    job_id: str
    template: str
    yaml_path: Path
    pdf_path: Path
    context_path: Path
    headline: str
    matched_tools: list[str]
    ats_score: int = 0
    ats_missing: list[str] | None = None


MANAGER_TITLE_KEYWORDS = ("manager", "director", "head", "vp", "principal")
GCP_KEYWORDS = {
    "gcp",
    "google cloud",
    "gke",
    "google kubernetes engine",
    "bigquery",
    "cloud run",
}
AZURE_KEYWORDS = {"azure", "aks", "arm template", "bicep", "azure devops"}


def _slugify(value: str) -> str:
    slug = value.lower().replace("–", " ").replace("—", " ")
    slug = re.sub(r"[^a-z0-9]+", "-", slug).strip("-")
    return slug[:60] or "job"


def _normalize_keywords(values: list[str] | None) -> set[str]:
    keywords: set[str] = set()
    for value in values or []:
        token = str(value).strip().lower()
        if token:
            keywords.add(token)
    return keywords


def _collect_job_keywords(job: dict[str, Any], details: dict[str, Any]) -> set[str]:
    parts = [
        job.get("title", ""),
        job.get("company", ""),
        details.get("requirements_summary", ""),
        details.get("description", ""),
        " ".join(details.get("technical_tools") or []),
    ]
    text = " ".join(str(part) for part in parts if part).lower()
    words = set(re.findall(r"[a-z0-9][a-z0-9+./-]{1,}", text))
    words.update(_normalize_keywords(details.get("technical_tools")))
    return words


def _pick_template(title: str, keywords: set[str], templates: dict[str, str]) -> str:
    title_lower = title.lower()
    if any(word in title_lower for word in MANAGER_TITLE_KEYWORDS) and "manager" in templates:
        return "manager"
    if keywords & GCP_KEYWORDS or "gcp" in " ".join(keywords):
        if "gcp" in templates:
            return "gcp"
    if keywords & AZURE_KEYWORDS and "azure" in templates:
        return "azure"
    return "default"


def _top_matching_tools(
    technical_tools: list[str] | None,
    keywords: set[str],
    limit: int = 4,
) -> list[str]:
    if technical_tools:
        return [tool for tool in technical_tools if str(tool).strip()][:limit]

    preferred = [
        "Kubernetes",
        "Terraform",
        "AWS",
        "GCP",
        "Azure",
        "Python",
        "CI/CD",
        "GitHub Actions",
        "ArgoCD",
        "OpenShift",
        "Docker",
        "Prometheus",
        "Grafana",
        "Linux",
    ]
    matched = [tool for tool in preferred if tool.lower() in " ".join(keywords)]
    return matched[:limit] or preferred[:3]


def _score_text(text: str, keywords: set[str]) -> int:
    lowered = text.lower()
    return sum(1 for keyword in keywords if keyword in lowered)


def _build_headline(title: str, tools: list[str]) -> str:
    clean_title = re.sub(r"\s+", " ", title).strip()
    if tools:
        return f"{clean_title} | {' | '.join(tools)}"
    return clean_title


def _pick_summary_theme(title: str, keywords: set[str], context: ResumeContext) -> str | None:
    title_lower = title.lower()
    if any(word in title_lower for word in MANAGER_TITLE_KEYWORDS) and context.manager_summary:
        return context.manager_summary
    if (keywords & GCP_KEYWORDS or "gcp" in " ".join(keywords)) and context.gcp_summary:
        return context.gcp_summary
    return context.ic_summary or None


def _tailor_summary(
    summary: list[str],
    title: str,
    tools: list[str],
    keywords: set[str],
    context: ResumeContext,
) -> list[str]:
    tailored = copy.deepcopy(summary) if summary else []
    theme = _pick_summary_theme(title, keywords, context)
    if theme:
        tailored = [theme]

    tool_phrase = ", ".join(tools[:6]) if tools else "cloud-native platforms"
    focus = "leadership and platform strategy" if any(
        word in title.lower() for word in MANAGER_TITLE_KEYWORDS
    ) else "hands-on platform engineering and production reliability"

    targeted = (
        f"Targeting this {title} role at {tool_phrase}, "
        f"bringing {focus}, automation, observability, and secure CI/CD delivery "
        f"for mission-critical systems."
    )
    tailored.append(targeted)

    if summary and len(summary) > 1:
        tailored.append(summary[-1])

    return tailored[:3]


def _merge_achievement_bullets(
    highlights: list[str],
    keywords: set[str],
    context: ResumeContext,
    limit: int = 6,
) -> list[str]:
    merged = list(highlights)
    existing = " ".join(highlights).lower()
    for bullet in context.achievement_bullets:
        if _score_text(bullet, keywords) < 2:
            continue
        if bullet.lower()[:40] in existing:
            continue
        merged.append(bullet)
    merged = sorted(merged, key=lambda item: _score_text(str(item), keywords), reverse=True)
    return merged[:limit]


def _tailor_experience(
    experience: list[dict[str, Any]],
    keywords: set[str],
    context: ResumeContext,
) -> list[dict[str, Any]]:
    tailored: list[dict[str, Any]] = []
    for index, role in enumerate(experience):
        role_copy = copy.deepcopy(role)
        highlights = role_copy.get("highlights") or []
        if index == 0:
            highlights = _merge_achievement_bullets(highlights, keywords, context)
        else:
            highlights = sorted(
                highlights,
                key=lambda item: _score_text(str(item), keywords),
                reverse=True,
            )
        role_copy["highlights"] = highlights
        tailored.append(role_copy)
    return tailored


def _tailor_skills(
    skills: list[dict[str, Any]],
    keywords: set[str],
) -> list[dict[str, Any]]:
    return sorted(
        copy.deepcopy(skills),
        key=lambda item: _score_text(
            f"{item.get('label', '')} {item.get('details', '')}",
            keywords,
        ),
        reverse=True,
    )


def _write_context_sidecar(
    path: Path,
    job: dict[str, Any],
    details: dict[str, Any],
    result_headline: str,
    tools: list[str],
    template_key: str,
    pdf_path: Path,
    ats: ATSAnalysis | None = None,
) -> None:
    lines = [
        f"# {job.get('title')} @ {job.get('company')}",
        "",
        f"- **Template:** {template_key}",
        f"- **Headline:** {result_headline}",
        f"- **ATS Score:** {ats.score if ats else 'n/a'}%",
        f"- **PDF:** {pdf_path}",
        f"- **Apply:** {job.get('apply_url')}",
        "",
        "## Job Requirements",
        (details.get("requirements_summary") or details.get("description", ""))[:2000]
        or "(not available)",
        "",
        "## Technical Tools",
        ", ".join(details.get("technical_tools") or tools) or "(not available)",
        "",
    ]
    if ats:
        lines.extend([
            "## ATS Keyword Match",
            f"Matched ({len(ats.matched_keywords)}): "
            + ", ".join(ats.matched_keywords[:20]),
            "",
            f"Missing ({len(ats.missing_keywords)}): "
            + ", ".join(ats.missing_keywords[:15]),
            "",
        ])
    lines.extend([
        "## Tailoring Context",
        "ATS-optimized using `context/resume_tailoring_context.md`",
        "",
    ])
    path.write_text("\n".join(lines))


def _tailor_cv_data(
    cv_data: dict[str, Any],
    job: dict[str, Any],
    details: dict[str, Any],
    context: ResumeContext,
) -> tuple[dict[str, Any], str, list[str]]:
    title = details.get("title") or job.get("title") or "DevOps Engineer"
    keywords = _collect_job_keywords(job, details)
    tools = _top_matching_tools(details.get("technical_tools"), keywords)
    headline = _build_headline(title, tools)

    tailored = copy.deepcopy(cv_data)
    tailored["headline"] = headline

    sections = tailored.setdefault("sections", {})
    sections["summary"] = _tailor_summary(
        sections.get("summary") or [], title, tools, keywords, context
    )
    if sections.get("experience"):
        sections["experience"] = _tailor_experience(
            sections["experience"], keywords, context
        )
    if sections.get("skills"):
        sections["skills"] = _tailor_skills(sections["skills"], keywords)

    return {"cv": tailored}, headline, tools


def build_resume_for_job(
    job: dict[str, Any],
    resume_config: dict[str, Any],
    *,
    monitor_root: Path,
) -> ResumeBuildResult:
    resume_dir = Path(resume_config["resume_dir"])
    templates = resume_config.get("templates") or {
        "default": resume_config.get("base_yaml", "samanth_nagulapally.yaml"),
    }
    output_dir = Path(resume_config.get("output_dir", "data/resumes"))
    if not output_dir.is_absolute():
        output_dir = monitor_root / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)

    details = fetch_job_details(
        job.get("hiring_cafe_url"),
        job.get("apply_url"),
        external_url=job.get("external_url"),
    )
    payload = job.get("payload_json")
    if isinstance(payload, str):
        import json

        payload = json.loads(payload)
    if payload:
        details.setdefault("technical_tools", payload.get("technical_tools"))
        details.setdefault("requirements_summary", payload.get("requirements_summary"))
        details.setdefault("title", payload.get("title"))

    keywords = _collect_job_keywords(job, details)
    template_key = _pick_template(job.get("title", ""), keywords, templates)
    template_name = templates.get(template_key) or templates["default"]
    template_path = resume_dir / template_name
    if not template_path.exists():
        raise FileNotFoundError(f"Resume template not found: {template_path}")

    with template_path.open() as handle:
        source = yaml.safe_load(handle)

    cv_data = source.get("cv", {})
    design = source.get("design")
    locale = source.get("locale")

    context_file = resume_config.get("context_file")
    if context_file:
        context_path = Path(context_file)
        if not context_path.is_absolute():
            context_path = monitor_root / context_path
        context = load_resume_context(context_path)
    else:
        context = load_resume_context()
    use_ats = resume_config.get("ats_optimize", True)
    ats_analysis: ATSAnalysis | None = None
    if use_ats:
        tailored_cv, ats_analysis, tools = tailor_cv_for_ats(cv_data, details, job)
        headline = tailored_cv.get("headline", "")
        tailored_doc = {"cv": tailored_cv}
    else:
        tailored_payload, headline, tools = _tailor_cv_data(cv_data, job, details, context)
        tailored_doc = {"cv": tailored_payload["cv"]}
    if design:
        tailored_doc["design"] = design
    if locale:
        tailored_doc["locale"] = locale

    company_slug = _slugify(job.get("company", "company"))
    job_slug = _slugify(job.get("title") or job.get("job_id", "job"))
    basename = f"{company_slug}-{job_slug}"[:80].rstrip("-")
    yaml_path = output_dir / f"{basename}.yaml"
    pdf_path = output_dir / f"{basename}.pdf"
    context_path = output_dir / f"{basename}.md"

    with yaml_path.open("w") as handle:
        yaml.safe_dump(tailored_doc, handle, sort_keys=False, allow_unicode=True)

    rendercv_bin = resume_config.get("rendercv_path", "rendercv")
    subprocess.run(
        [rendercv_bin, "render", str(yaml_path)],
        cwd=resume_dir,
        check=True,
        capture_output=True,
        text=True,
    )

    rendered_pdf = resume_dir / "rendercv_output" / "Samanth_Nagulapally_CV.pdf"
    if not rendered_pdf.exists():
        raise FileNotFoundError(f"RenderCV did not produce PDF at {rendered_pdf}")

    shutil.copy2(rendered_pdf, pdf_path)
    _write_context_sidecar(
        context_path, job, details, headline, tools, template_key, pdf_path, ats_analysis
    )

    return ResumeBuildResult(
        job_id=job["job_id"],
        template=template_key,
        yaml_path=yaml_path,
        pdf_path=pdf_path,
        context_path=context_path,
        headline=headline,
        matched_tools=tools,
        ats_score=ats_analysis.score if ats_analysis else 0,
        ats_missing=ats_analysis.missing_keywords if ats_analysis else None,
    )