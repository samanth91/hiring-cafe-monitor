"""Orchestrates fetch, resume tailoring, and apply — used by CLI and REST API."""

from __future__ import annotations

import json
import re
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from apply import JobApplier
from fetcher import JobListing, detect_ats, fetch_jobs
from job_details import fetch_external_job
from notify import notify_new_jobs
from resume_builder import build_resume_for_job
from settings import ROOT, apply_runtime_paths
from store import JobStore


def load_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path}. Copy {path.with_suffix('.example.json')} and edit it."
        )
    with path.open() as handle:
        return json.load(handle)


def deep_merge(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    merged = deepcopy(base)
    for key, value in overrides.items():
        if (
            key in merged
            and isinstance(merged[key], dict)
            and isinstance(value, dict)
        ):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def passes_filters(job: JobListing, config: dict[str, Any]) -> tuple[bool, str | None]:
    if config.get("skip_promoted", True) and job.is_promoted:
        return False, "promoted listing"

    min_salary = config.get("min_yearly_salary")
    if min_salary is not None and job.yearly_max is not None:
        if job.yearly_max < float(min_salary):
            return False, f"salary below minimum ({job.yearly_max} < {min_salary})"

    preferred = config.get("preferred_workplace_types") or []
    if preferred and job.workplace_type and job.workplace_type not in preferred:
        return False, f"workplace type '{job.workplace_type}' not preferred"

    return True, None


@dataclass
class PipelineSteps:
    fetch: bool = True
    notify: bool = True
    prepare_resumes: bool = True
    prepare_all_jobs: bool = True
    apply: bool = True
    external_jobs: bool = True


@dataclass
class ExternalJobRequest:
    url: str
    company: str
    title: str | None = None


@dataclass
class PipelineRequest:
    search_url: str | None = None
    config_overrides: dict[str, Any] = field(default_factory=dict)
    profile_overrides: dict[str, Any] = field(default_factory=dict)
    external_jobs: list[ExternalJobRequest] = field(default_factory=list)
    steps: PipelineSteps = field(default_factory=PipelineSteps)


def prepare_resume_for_jobs(
    store: JobStore,
    jobs: list[dict[str, Any]],
    resume_config: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    prepared: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    for job in jobs:
        try:
            result = build_resume_for_job(job, resume_config, monitor_root=ROOT)
            store.mark_resume_ready(
                job["job_id"],
                str(result.yaml_path),
                str(result.pdf_path),
            )
            prepared.append(
                {
                    "job_id": job["job_id"],
                    "title": job["title"],
                    "company": job["company"],
                    "template": result.template,
                    "pdf_path": str(result.pdf_path),
                    "yaml_path": str(result.yaml_path),
                    "headline": result.headline,
                    "ats_score": result.ats_score,
                    "ats_missing": result.ats_missing,
                }
            )
        except Exception as exc:
            failed.append(
                {
                    "job_id": job.get("job_id"),
                    "title": job.get("title"),
                    "company": job.get("company"),
                    "error": str(exc),
                }
            )

    return prepared, failed


def apply_to_ready_jobs(
    store: JobStore,
    config: dict[str, Any],
    profile: dict[str, Any],
    *,
    candidate_jobs: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    apply_cfg = config.get("apply", {})
    if not apply_cfg.get("enabled"):
        return []

    supported = set(apply_cfg.get("supported_ats") or [])
    max_apps = int(apply_cfg.get("max_applications_per_run", 10))
    jobs = candidate_jobs or store.get_jobs_by_status("resume_ready")

    applier = JobApplier(profile, apply_cfg)
    results: list[dict[str, Any]] = []

    for job in jobs:
        if len(results) >= max_apps:
            break

        full_job = store.get_job(job["job_id"]) or job
        ats = (full_job.get("ats") or detect_ats(full_job.get("apply_url", ""))).lower()
        if ats not in supported:
            continue

        job_profile = profile.copy()
        if full_job.get("resume_pdf_path"):
            job_profile["resume_path"] = full_job["resume_pdf_path"]
        applier.profile = job_profile

        result = applier.apply(full_job)
        store.record_apply_attempt(
            full_job["job_id"],
            result.ats,
            result.result,
            result.details,
        )
        results.append(
            {
                "job_id": full_job["job_id"],
                "title": full_job["title"],
                "company": full_job["company"],
                "ats": result.ats,
                "result": result.result,
                "details": result.details,
                "apply_url": full_job.get("apply_url"),
                "resume_pdf_path": full_job.get("resume_pdf_path"),
            }
        )

    return results


def process_external_job(
    store: JobStore,
    resume_config: dict[str, Any],
    external: ExternalJobRequest,
) -> dict[str, Any]:
    details = fetch_external_job(external.url)
    job_title = external.title or details.get("title") or "Engineer"
    slug_source = f"{external.company}_{job_title}".lower().replace("–", " ").replace("—", " ")
    job_id = re.sub(r"[^a-z0-9]+", "_", slug_source).strip("_")

    job = {
        "job_id": job_id,
        "title": job_title,
        "company": external.company,
        "location": details.get("location"),
        "apply_url": external.url,
        "hiring_cafe_url": None,
        "external_url": external.url,
        "payload_json": json.dumps(details),
    }

    store.upsert_job_from_dict(job)
    prepared, failed = prepare_resume_for_jobs(
        store, [store.get_job(job_id) or job], resume_config
    )
    if prepared:
        return {"status": "ok", **prepared[0]}
    if failed:
        return {"status": "error", **failed[0]}
    return {"status": "error", "error": "No resume generated"}


def fetch_and_track(
    store: JobStore,
    config: dict[str, Any],
    *,
    notify: bool = True,
) -> dict[str, Any]:
    jobs = fetch_jobs(config["search_url"])
    new_jobs: list[dict[str, Any]] = []
    filtered_out = 0

    for job in jobs:
        allowed, reason = passes_filters(job, config)
        if not allowed:
            filtered_out += 1
            continue

        is_new = store.upsert_job(job)
        if is_new:
            new_jobs.append(
                {
                    "job_id": job.job_id,
                    "title": job.title,
                    "company": job.company,
                    "location": job.location,
                    "apply_url": job.apply_url,
                    "hiring_cafe_url": job.hiring_cafe_url,
                    "ats": detect_ats(job.apply_url),
                    "workplace_type": job.workplace_type,
                }
            )

    if notify and new_jobs:
        notify_cfg = config.get("notify", {})
        notify_new_jobs(
            new_jobs,
            macos_notifications=bool(notify_cfg.get("macos_notifications", True)),
            open_apply_links=bool(notify_cfg.get("open_apply_links_in_browser", False)),
            max_links_to_open=int(notify_cfg.get("max_links_to_open", 5)),
        )

    for job in new_jobs:
        store.mark_notified(job["job_id"])

    return {
        "jobs_found": len(jobs),
        "filtered_out": filtered_out,
        "new_jobs": new_jobs,
    }


def classify_jobs_by_apply_mode(jobs: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    supported = {"greenhouse", "lever", "ashby"}
    auto, manual = [], []
    for job in jobs:
        ats = (job.get("ats") or detect_ats(job.get("apply_url", ""))).lower()
        entry = {
            "job_id": job["job_id"],
            "title": job["title"],
            "company": job["company"],
            "ats": ats,
            "status": job.get("status"),
            "apply_url": job.get("apply_url"),
            "resume_pdf_path": job.get("resume_pdf_path"),
        }
        if ats in supported:
            auto.append(entry)
        else:
            manual.append(entry)
    return {"auto_apply": auto, "manual_apply": manual}


def run_pipeline(
    config_path: Path,
    profile_path: Path,
    db_path: Path,
    request: PipelineRequest | dict[str, Any] | None = None,
) -> dict[str, Any]:
    if isinstance(request, dict):
        steps_data = request.get("steps") or {}
        external = [
            ExternalJobRequest(**item)
            for item in request.get("external_jobs") or []
        ]
        steps = PipelineSteps()
        for key, value in steps_data.items():
            if hasattr(steps, key):
                setattr(steps, key, value)
        request = PipelineRequest(
            search_url=request.get("search_url"),
            config_overrides=request.get("config") or request.get("config_overrides") or {},
            profile_overrides=request.get("profile") or request.get("profile_overrides") or {},
            external_jobs=external,
            steps=steps,
        )
    elif request is None:
        request = PipelineRequest()

    config = apply_runtime_paths(load_json(config_path))
    profile = load_json(profile_path)

    if request.config_overrides:
        config = deep_merge(config, request.config_overrides)
        config = apply_runtime_paths(config)
    if request.search_url:
        config["search_url"] = request.search_url
    if request.profile_overrides:
        profile = deep_merge(profile, request.profile_overrides)

    store = JobStore(db_path)
    response: dict[str, Any] = {
        "success": True,
        "steps": {},
    }

    try:
        if request.steps.fetch:
            fetch_result = fetch_and_track(
                store, config, notify=request.steps.notify
            )
            response["steps"]["fetch"] = fetch_result

            resume_cfg = config.get("resume", {})
            if (
                resume_cfg.get("enabled")
                and resume_cfg.get("auto_prepare_for_new_jobs")
                and request.steps.prepare_resumes
                and not request.steps.prepare_all_jobs
                and fetch_result["new_jobs"]
            ):
                new_rows = [
                    store.get_job(j["job_id"]) or j for j in fetch_result["new_jobs"]
                ]
                prepared, failed = prepare_resume_for_jobs(store, new_rows, resume_cfg)
                response["steps"]["prepare_new_resumes"] = {
                    "prepared": prepared,
                    "failed": failed,
                }

        if request.steps.prepare_resumes and request.steps.prepare_all_jobs:
            resume_cfg = config.get("resume", {})
            if resume_cfg.get("enabled"):
                jobs = store.get_all_jobs()
                prepared, failed = prepare_resume_for_jobs(store, jobs, resume_cfg)
                response["steps"]["prepare_resumes"] = {
                    "prepared_count": len(prepared),
                    "failed_count": len(failed),
                    "prepared": prepared,
                    "failed": failed,
                }

        if request.steps.external_jobs and request.external_jobs:
            resume_cfg = config.get("resume", {})
            external_results = []
            for item in request.external_jobs:
                try:
                    external_results.append(
                        process_external_job(store, resume_cfg, item)
                    )
                except Exception as exc:
                    external_results.append(
                        {
                            "status": "error",
                            "company": item.company,
                            "url": item.url,
                            "error": str(exc),
                        }
                    )
            response["steps"]["external_jobs"] = external_results

        if request.steps.apply:
            apply_results = apply_to_ready_jobs(store, config, profile)
            response["steps"]["apply"] = {
                "attempted_count": len(apply_results),
                "results": apply_results,
            }

        tracker = store.get_tracker_summary()
        all_jobs = store.get_all_jobs()
        response["tracker"] = tracker
        response["apply_classification"] = classify_jobs_by_apply_mode(all_jobs)

        store.log_run(
            jobs_found=response.get("steps", {}).get("fetch", {}).get("jobs_found", 0),
            new_jobs=len(response.get("steps", {}).get("fetch", {}).get("new_jobs", [])),
            applications_attempted=len(
                response.get("steps", {}).get("apply", {}).get("results", [])
            ),
            details={"source": "api_orchestrator"},
        )
    except Exception as exc:
        response["success"] = False
        response["error"] = str(exc)

    return response