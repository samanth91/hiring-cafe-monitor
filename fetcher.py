"""Fetch and parse job listings from hiring.cafe search pages."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import requests

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
)


@dataclass
class JobListing:
    job_id: str
    title: str
    company: str
    location: str
    apply_url: str
    hiring_cafe_url: str | None
    source: str
    workplace_type: str | None
    commitment: str | None
    yearly_min: float | None
    yearly_max: float | None
    posted_at: str | None
    requirements_summary: str | None
    technical_tools: list[str]
    is_promoted: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "title": self.title,
            "company": self.company,
            "location": self.location,
            "apply_url": self.apply_url,
            "hiring_cafe_url": self.hiring_cafe_url,
            "source": self.source,
            "workplace_type": self.workplace_type,
            "commitment": self.commitment,
            "yearly_min": self.yearly_min,
            "yearly_max": self.yearly_max,
            "posted_at": self.posted_at,
            "requirements_summary": self.requirements_summary,
            "technical_tools": self.technical_tools,
            "is_promoted": self.is_promoted,
        }


def _extract_next_data(html: str) -> dict[str, Any]:
    match = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if not match:
        raise ValueError("Could not find __NEXT_DATA__ on hiring.cafe page")
    return json.loads(match.group(1))


def _slug_for_hit(html: str, hit: dict[str, Any]) -> str | None:
    object_id = hit.get("objectID") or hit.get("id")
    if not object_id:
        return None

    idx = html.find(str(object_id))
    if idx == -1:
        return None

    window = html[max(0, idx - 800) : idx + 800]
    slug_match = re.search(r"/job/([a-z0-9-]+)", window)
    if slug_match:
        return slug_match.group(1)
    return None


def _parse_hit(html: str, hit: dict[str, Any]) -> JobListing | None:
    v5 = hit.get("v5_processed_job_data") or {}
    apply_url = hit.get("apply_url") or hit.get("hc_apply_url")
    if not apply_url:
        return None

    slug = hit.get("hc_pinned_slug") or _slug_for_hit(html, hit)
    hiring_cafe_url = f"https://hiring.cafe/job/{slug}" if slug else None

    technical_tools = v5.get("technical_tools") or []
    if isinstance(technical_tools, str):
        technical_tools = [technical_tools]

    return JobListing(
        job_id=str(hit.get("objectID") or hit.get("id")),
        title=(
            hit.get("job_title")
            or hit.get("hc_title")
            or v5.get("core_job_title")
            or "Unknown title"
        ),
        company=v5.get("company_name") or "Unknown company",
        location=v5.get("formatted_workplace_location") or "Unknown location",
        apply_url=apply_url,
        hiring_cafe_url=hiring_cafe_url,
        source=str(hit.get("source") or ""),
        workplace_type=v5.get("workplace_type"),
        commitment=v5.get("commitment"),
        yearly_min=_to_float(v5.get("yearly_min_compensation")),
        yearly_max=_to_float(v5.get("yearly_max_compensation")),
        posted_at=v5.get("estimated_publish_date"),
        requirements_summary=v5.get("requirements_summary"),
        technical_tools=list(technical_tools),
        is_promoted=bool(hit.get("is_hc_pinned")),
    )


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def detect_ats(apply_url: str) -> str:
    host = urlparse(apply_url).netloc.lower()
    if "greenhouse.io" in host or "grnhse" in apply_url:
        return "greenhouse"
    if "lever.co" in host:
        return "lever"
    if "ashbyhq.com" in host:
        return "ashby"
    if "myworkdayjobs.com" in host or "workday" in host:
        return "workday"
    if "adp.com" in host:
        return "adp"
    if "pinpointhq.com" in host:
        return "pinpoint"
    if "icims.com" in host:
        return "icims"
    if "taleo.net" in host:
        return "taleo"
    return "unknown"


def fetch_jobs(search_url: str, timeout: int = 30) -> list[JobListing]:
    response = requests.get(
        search_url,
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    response.raise_for_status()

    page_props = _extract_next_data(response.text)["props"]["pageProps"]
    hits = page_props.get("ssrHits") or []

    jobs: list[JobListing] = []
    for hit in hits:
        job = _parse_hit(response.text, hit)
        if job:
            jobs.append(job)
    return jobs