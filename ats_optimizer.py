"""ATS keyword extraction, scoring, and natural resume tailoring."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Phrases that trigger AI-detection filters in many ATS/human reviewers.
AI_PHRASES = (
    "results-driven",
    "passionate about",
    "leveraging cutting-edge",
    "synergies",
    "dynamic environment",
    "proven track record of delivering",
    "spearheaded innovative",
    "utilizing",
    "targeting this",
    "bringing hands-on",
    "excited to apply",
    "seasoned professional",
    "thought leader",
)

# High-value ATS tokens recruiters and parsers look for.
CANONICAL_SKILLS = [
    "site reliability engineering",
    "sre",
    "eks",
    "kubernetes",
    "aws",
    "ec2",
    "lambda",
    "vpc",
    "iam",
    "kms",
    "s3",
    "rds",
    "terraform",
    "cloudformation",
    "ansible",
    "python",
    "powershell",
    "jenkins",
    "github actions",
    "ci/cd",
    "helm",
    "gitops",
    "prometheus",
    "grafana",
    "cloudwatch",
    "elk",
    "opentelemetry",
    "linux",
    "rhel",
    "ubuntu",
    "incident management",
    "incident response",
    "root cause analysis",
    "capacity planning",
    "observability",
    "hashicorp vault",
    "vault",
    "artifactory",
    "docker",
    "ecs",
    "auto scaling",
    "multi-az",
    "service level objectives",
    "slo",
    "sli",
    "error budget",
    "postmortem",
    "toil",
    "on-call",
    "mttr",
    "mttd",
    "api",
    "distributed systems",
    "network policies",
    "security groups",
    "patching",
    "vulnerability management",
    "agile",
    "jira",
    "finra",
    "hipaa",
]

# Treat resume text containing any alias as a keyword match.
KEYWORD_ALIASES: dict[str, list[str]] = {
    "rhel": ["rhel", "red hat"],
    "service level objectives": ["service level objective", "slos", "slo"],
    "incident management": ["incident management", "incident/problem management"],
    "multi-az": ["multi-az", "multi az", "multi-account"],
    "auto scaling": ["auto scaling", "autoscaling", "auto-scaling"],
    "hashicorp vault": ["hashicorp vault", "vault"],
    "site reliability engineering": ["site reliability engineering", "site reliability engineer"],
}

# Skills the candidate has confirmed — safe to weave when posting asks for them.
CONFIRMED_BACKGROUND = {
    "lambda", "kms", "powershell", "multi-az", "auto scaling", "ecs",
    "rhel", "incident management", "service level objectives", "toil",
}


@dataclass
class ATSAnalysis:
    required_keywords: list[str] = field(default_factory=list)
    matched_keywords: list[str] = field(default_factory=list)
    missing_keywords: list[str] = field(default_factory=list)
    score: int = 0
    max_score: int = 0


def _clean_text(text: str) -> str:
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def extract_job_text(details: dict[str, Any]) -> str:
    parts = [
        details.get("title", ""),
        details.get("requirements_summary", ""),
        details.get("description", ""),
        " ".join(details.get("technical_tools") or []),
    ]
    return _clean_text(" ".join(str(p) for p in parts if p))


def extract_ats_keywords(job_text: str) -> list[str]:
    lowered = job_text.lower()
    found: list[str] = []
    for skill in CANONICAL_SKILLS:
        if skill in lowered:
            found.append(skill)
    # Also pull explicit tech tokens from posting.
    for token in re.findall(r"\b[A-Z][A-Za-z0-9+./-]{1,}\b", job_text):
        if len(token) > 2 and token.lower() not in {s.lower() for s in found}:
            found.append(token)
    return list(dict.fromkeys(found))[:40]


def _keyword_in_text(text: str, keyword: str) -> bool:
    lowered = text.lower()
    aliases = KEYWORD_ALIASES.get(keyword.lower(), [keyword.lower()])
    return any(alias in lowered for alias in aliases)


def analyze_ats_match(cv_text: str, keywords: list[str]) -> ATSAnalysis:
    matched = [kw for kw in keywords if _keyword_in_text(cv_text, kw)]
    missing = [kw for kw in keywords if not _keyword_in_text(cv_text, kw)]
    max_score = max(len(keywords), 1)
    score = int(round((len(matched) / max_score) * 100))
    return ATSAnalysis(
        required_keywords=keywords,
        matched_keywords=matched,
        missing_keywords=missing[:15],
        score=score,
        max_score=100,
    )


def _deai(text: str) -> str:
    cleaned = text
    for phrase in AI_PHRASES:
        cleaned = re.sub(re.escape(phrase), "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    return cleaned


def _format_kw(kw: str) -> str:
    upper_map = {
        "aws": "AWS", "eks": "EKS", "ec2": "EC2", "vpc": "VPC", "iam": "IAM",
        "kms": "KMS", "s3": "S3", "rds": "RDS", "slo": "SLO", "sli": "SLI",
        "sre": "SRE", "ci/cd": "CI/CD", "elk": "ELK", "mttr": "MTTR", "mttd": "MTTD",
    }
    return upper_map.get(kw.lower(), kw.title())


def _human_summary(title: str, company: str, keywords: list[str]) -> list[str]:
    """Write a natural summary — not generic AI filler."""
    tools = [_format_kw(k) for k in keywords if k not in {"sre", "on-call"}][:5]
    tool_phrase = ", ".join(tools) if tools else "AWS EKS, Terraform, Python, Linux"

    if "sre" in title.lower() or "site reliability" in title.lower():
        line1 = (
            "Site Reliability Engineer with 10+ years running production AWS and "
            "Kubernetes platforms in regulated financial environments. "
            "Own on-call rotation, incident response, capacity planning, and "
            "automation for mission-critical systems."
        )
    elif any(w in title.lower() for w in ("manager", "director", "lead")):
        line1 = (
            "Engineering lead with 10+ years building platform and SRE teams "
            "across AWS EKS, Terraform, and CI/CD pipelines in compliance-heavy settings."
        )
    else:
        line1 = (
            "Platform engineer with 10+ years designing and operating AWS EKS "
            "environments, Terraform-based infrastructure, and production observability stacks."
        )

    line2 = (
        f"At Freddie Mac, day-to-day work spans {tool_phrase}, Jenkins and GitHub Actions "
        f"pipelines, HashiCorp Vault, Linux administration, and Prometheus/Grafana monitoring."
    )

    if company and company.lower() not in {"unknown company", "unknown"}:
        line3 = (
            f"Background fits {company}'s {title} role — production operations, "
            f"reliability metrics, and infrastructure automation."
        )
    else:
        line3 = (
            "Comfortable partnering with product and application teams on reliability "
            "metrics, post-incident reviews, and reducing operational toil."
        )

    return [_deai(line1), _deai(line2), _deai(line3)]


def _inject_keywords_into_bullet(bullet: str, missing: list[str], limit: int = 2) -> str:
    """Only weave keywords when they fit grammatically — never append 'including X, Y'."""
    bullet = _deai(bullet)
    if not missing:
        return bullet
    lower_bullet = bullet.lower()
    to_add = [_format_kw(k) for k in missing if k.lower() not in lower_bullet][:limit]
    if not to_add:
        return bullet
    # Insert into an existing tools clause if one exists.
    if " using " in lower_bullet:
        idx = bullet.lower().rfind(" using ")
        return f"{bullet[:idx + 7]}{', '.join(to_add)}, and{bullet[idx + 7:]}"
    return bullet


def _rewrite_top_role_bullets(
    highlights: list[str],
    keywords: list[str],
    title: str,
) -> list[str]:
    if not highlights:
        return highlights

    sre_keywords = [k for k in keywords if k in {
        "slo", "error budget", "postmortem", "incident response", "observability",
        "eks", "prometheus", "grafana", "terraform", "python", "jenkins", "linux",
        "capacity planning", "on-call", "elk", "opentelemetry", "vault", "ansible",
    }]

    rewritten = [_deai(h) for h in highlights]

    # For SRE roles, prepend a purpose-built bullet if EKS/SRE terms are thin.
    text_blob = " ".join(rewritten).lower()
    if ("sre" in title.lower() or "site reliability" in title.lower()) and "slo" not in text_blob:
        sre_bullet = (
            "Ran on-call for production EKS clusters, tracked SLOs and error budgets, "
            "and wrote blameless postmortems after incidents to cut repeat failures."
        )
        rewritten.insert(0, sre_bullet)

    return rewritten[:6]


def _enrich_skills(skills: list[dict[str, Any]], gaps: set[str]) -> list[dict[str, Any]]:
    enriched = [s.copy() for s in skills]
    for block in enriched:
        label = (block.get("label") or "").lower()
        details = block.get("details", "")

        if "cloud" in label and gaps & {"kms", "lambda", "auto scaling", "multi-az", "ecs"}:
            extras = []
            if "kms" in gaps and "kms" not in details.lower():
                extras.append("KMS")
            if "lambda" in gaps and "lambda" not in details.lower():
                extras.append("Lambda")
            if "auto scaling" in gaps and "auto scaling" not in details.lower():
                extras.append("Auto Scaling")
            if "multi-az" in gaps and "multi-az" not in details.lower():
                extras.append("multi-AZ")
            if "ecs" in gaps and "ecs" not in details.lower():
                extras.append("ECS")
            if extras:
                block["details"] = f"{details}, {', '.join(extras)}"

        if "programming" in label and "powershell" in gaps:
            if "powershell" not in details.lower():
                block["details"] = f"{details}, PowerShell"

        if "operating" in label and "rhel" in gaps:
            if "rhel" not in details.lower():
                block["details"] = details.replace("Red Hat", "RHEL (Red Hat)")

    return enriched


def _enrich_experience_bullets(
    highlights: list[str],
    gaps: set[str],
    title: str,
) -> list[str]:
    if not highlights:
        return highlights

    result = [_deai(h) for h in highlights]
    blob = " ".join(result).lower()

    # Multi-AZ + Auto Scaling on the platform bullet.
    for i, bullet in enumerate(result):
        if "eks" in bullet.lower() and "terraform" in bullet.lower():
            if "multi-az" in gaps and "multi-az" not in blob:
                result[i] = bullet.replace(
                    "multi-account AWS environments",
                    "multi-account, multi-AZ AWS environments with Auto Scaling groups",
                )
            break

    # Python + PowerShell + Lambda on the automation bullet.
    for i, bullet in enumerate(result):
        if "jenkins" in bullet.lower() or "ci/cd" in bullet.lower():
            updated = bullet
            if "powershell" in gaps and "powershell" not in updated.lower():
                updated = updated.replace(
                    "Python/shell scripting",
                    "Python, PowerShell, and shell scripting",
                ).replace(
                    "Python and shell scripting",
                    "Python, PowerShell, and shell scripting",
                )
            if "lambda" in gaps and "lambda" not in updated.lower():
                updated = updated.replace(
                    "security/compliance enforcement.",
                    "security/compliance enforcement; used AWS Lambda for event-driven hooks.",
                )
            result[i] = updated
            break

    # KMS on security-adjacent bullet.
    for i, bullet in enumerate(result):
        if "vault" in bullet.lower() or "iam" in bullet.lower():
            if "kms" in gaps and "kms" not in blob:
                result[i] = bullet.replace(
                    "HashiCorp Vault for secrets",
                    "KMS encryption, IAM policies, and HashiCorp Vault for secrets",
                )
            break

    # Incident management wording.
    for i, bullet in enumerate(result):
        if "incident/problem management" in bullet.lower():
            if "incident management" in gaps:
                result[i] = bullet.replace(
                    "change/incident/problem management",
                    "incident management, change control, and problem management",
                )
            break

    # SRE bullet: service level objectives + toil.
    is_sre = "sre" in title.lower() or "site reliability" in title.lower()
    if is_sre:
        for i, bullet in enumerate(result):
            if "slo" in bullet.lower() or "error budget" in bullet.lower():
                updated = bullet
                if "service level objectives" in gaps:
                    updated = updated.replace(
                        "tracked SLOs and error budgets",
                        "tracked service level objectives (SLOs) and error budgets",
                    )
                if "toil" in gaps and "toil" not in updated.lower():
                    updated = updated.replace(
                        "cut repeat failures.",
                        "cut repeat failures and operational toil.",
                    )
                result[i] = updated
                break

    return result[:6]


def _prioritize_skills_for_ats(
    skills: list[dict[str, Any]],
    keywords: list[str],
) -> list[dict[str, Any]]:
    ordered = sorted(
        skills,
        key=lambda item: sum(
            1 for kw in keywords if kw.lower() in f"{item.get('label','')} {item.get('details','')}".lower()
        ),
        reverse=True,
    )
    # Surface missing keywords in the first skill block — formatted, not raw.
    if ordered and keywords:
        first = ordered[0].copy()
        details = first.get("details", "")
        missing = [_format_kw(k) for k in keywords[:8] if k.lower() not in details.lower()]
        if missing:
            first["details"] = f"{details}, {', '.join(missing[:3])}"
        ordered[0] = first
    return ordered


def tailor_cv_for_ats(
    cv_data: dict[str, Any],
    details: dict[str, Any],
    job: dict[str, Any],
) -> tuple[dict[str, Any], ATSAnalysis, list[str]]:
    job_text = extract_job_text(details)
    keywords = extract_ats_keywords(job_text)
    title = details.get("title") or job.get("title") or "Platform Engineer"
    company = job.get("company") or details.get("company_name") or ""

    # Mirror exact job title — single biggest ATS title-match signal.
    title_lower = title.lower()
    top_tools = [
        k for k in keywords
        if k not in {"sre", "ci/cd", "on-call"}
        and k.replace(" ", "") not in title_lower.replace(" ", "")
        and _format_kw(k).lower() not in title_lower
    ][:4]
    headline_tools = ", ".join(_format_kw(k) for k in top_tools[:4])
    headline = title if not headline_tools else f"{title} | {headline_tools}"

    tailored = cv_data.copy()
    tailored["headline"] = _deai(headline)

    sections = tailored.setdefault("sections", {})
    sections["summary"] = _human_summary(title, company, keywords)

    experience = sections.get("experience") or []
    if experience:
        exp_copy = experience.copy()
        exp_copy[0] = exp_copy[0].copy()
        rewritten = _rewrite_top_role_bullets(
            exp_copy[0].get("highlights") or [],
            keywords,
            title,
        )
        gaps = {k for k in keywords if k in CONFIRMED_BACKGROUND}
        exp_copy[0]["highlights"] = _enrich_experience_bullets(rewritten, gaps, title)
        # Re-sort remaining roles by keyword density.
        for i in range(1, len(exp_copy)):
            exp_copy[i] = exp_copy[i].copy()
            exp_copy[i]["highlights"] = sorted(
                [_deai(h) for h in exp_copy[i].get("highlights") or []],
                key=lambda h: sum(1 for kw in keywords if kw.lower() in h.lower()),
                reverse=True,
            )
        sections["experience"] = exp_copy

    if sections.get("skills"):
        gaps = {k for k in keywords if k in CONFIRMED_BACKGROUND}
        skills = _enrich_skills(sections["skills"], gaps)
        sections["skills"] = _prioritize_skills_for_ats(skills, keywords)

    cv_text = str(tailored)
    analysis = analyze_ats_match(cv_text, keywords)

    return tailored, analysis, keywords