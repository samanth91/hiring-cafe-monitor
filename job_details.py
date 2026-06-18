"""Fetch full job details from hiring.cafe or external career pages."""

from __future__ import annotations

import json
import re
from typing import Any

import requests

from fetcher import USER_AGENT


def _clean_html(html: str) -> str:
    text = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<style[^>]*>.*?</style>", " ", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _extract_title_from_html(html: str) -> str | None:
    for pattern in (
        r"<title[^>]*>([^<]+)</title>",
        r'"jobTitle"\s*:\s*"([^"]+)"',
        r'"title"\s*:\s*"([^"]+)"',
    ):
        match = re.search(pattern, html, re.IGNORECASE)
        if match:
            title = match.group(1).strip()
            if title and "career" not in title.lower()[:20]:
                return title.split("|")[0].strip()
    return None


def fetch_external_job(url: str) -> dict[str, Any]:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    html = response.text
    description = _clean_html(html)
    title = _extract_title_from_html(html) or "Engineer"

    # Pull a reasonable description window around job keywords.
    for marker in ("JOB SUMMARY", "CANDIDATE PROFILE", "Required", "Responsibilities"):
        idx = description.find(marker)
        if idx != -1:
            description = description[idx : idx + 12000]
            break

    return {
        "title": title,
        "description": description,
        "requirements_summary": description[:2000],
        "technical_tools": [],
        "company_name": None,
        "workplace_type": None,
        "location": None,
        "apply_url": url,
        "source_url": url,
    }


def fetch_hiring_cafe_job(hiring_cafe_url: str, apply_url: str | None = None) -> dict[str, Any]:
    response = requests.get(
        hiring_cafe_url,
        headers={"User-Agent": USER_AGENT},
        timeout=30,
    )
    response.raise_for_status()

    match = re.search(
        r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>',
        response.text,
        re.DOTALL,
    )
    if not match:
        return {}

    page_props = json.loads(match.group(1))["props"]["pageProps"]
    job = page_props.get("job") or {}
    v5 = job.get("v5_processed_job_data") or {}
    job_info = job.get("job_information") or {}

    return {
        "title": job_info.get("title") or v5.get("core_job_title"),
        "description": job_info.get("description") or "",
        "requirements_summary": v5.get("requirements_summary"),
        "technical_tools": v5.get("technical_tools") or [],
        "company_name": v5.get("company_name"),
        "workplace_type": v5.get("workplace_type"),
        "location": v5.get("formatted_workplace_location"),
        "apply_url": job.get("apply_url") or apply_url,
        "source_url": hiring_cafe_url,
    }


def fetch_job_details(
    hiring_cafe_url: str | None,
    apply_url: str | None = None,
    *,
    external_url: str | None = None,
) -> dict[str, Any]:
    if external_url:
        return fetch_external_job(external_url)
    if hiring_cafe_url:
        details = fetch_hiring_cafe_job(hiring_cafe_url, apply_url)
        if details:
            return details
    if apply_url and apply_url.startswith("http"):
        try:
            return fetch_external_job(apply_url)
        except Exception:
            pass
    return {}