"""REST API for the hiring.cafe monitor pipeline."""

from __future__ import annotations

import os
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from orchestrator import (
    ExternalJobRequest,
    PipelineSteps,
    classify_jobs_by_apply_mode,
    load_json,
    run_pipeline,
)
from settings import DEFAULT_CONFIG, DEFAULT_DB, DEFAULT_PROFILE
from store import JobStore

API_KEY = os.environ.get("HCM_API_KEY", "")


class ExternalJobPayload(BaseModel):
    url: str
    company: str
    title: str | None = None


class PipelineStepsPayload(BaseModel):
    fetch: bool = True
    notify: bool = True
    prepare_resumes: bool = True
    prepare_all_jobs: bool = True
    apply: bool = True
    external_jobs: bool = True


class PipelinePayload(BaseModel):
    """Submit this JSON to run the full workflow."""

    search_url: str | None = Field(
        default=None,
        description="Override hiring.cafe search URL from config",
    )
    config: dict[str, Any] = Field(
        default_factory=dict,
        description="Deep-merge overrides into config.json (e.g. apply.enabled)",
    )
    profile: dict[str, Any] = Field(
        default_factory=dict,
        description="Deep-merge overrides into profile.json",
    )
    external_jobs: list[ExternalJobPayload] = Field(
        default_factory=list,
        description="Optional external postings to fetch and tailor (e.g. Marriott)",
    )
    steps: PipelineStepsPayload = Field(default_factory=PipelineStepsPayload)


class MarkAppliedPayload(BaseModel):
    notes: str | None = None
    resume_path: str | None = None


class MarkSkippedPayload(BaseModel):
    reason: str


def require_api_key(x_api_key: str | None = Header(default=None)) -> None:
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key")


app = FastAPI(
    title="Hiring Cafe Monitor API",
    description="Fetch jobs, ATS-tailor resumes, and prefill applications via JSON.",
    version="1.0.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/pipeline")
def execute_pipeline(
    payload: PipelinePayload,
    _: None = Depends(require_api_key),
) -> dict[str, Any]:
    """Run the full pipeline: fetch → tailor resumes → apply (supported ATS)."""
    request = {
        "search_url": payload.search_url,
        "config": payload.config,
        "profile": payload.profile,
        "external_jobs": [job.model_dump() for job in payload.external_jobs],
        "steps": payload.steps.model_dump(),
    }
    return run_pipeline(DEFAULT_CONFIG, DEFAULT_PROFILE, DEFAULT_DB, request)


@app.get("/api/v1/tracker")
def tracker(_: None = Depends(require_api_key)) -> dict[str, Any]:
    store = JobStore(DEFAULT_DB)
    summary = store.get_tracker_summary()
    all_jobs = store.get_all_jobs()
    return {
        **summary,
        "apply_classification": classify_jobs_by_apply_mode(all_jobs),
    }


@app.get("/api/v1/jobs")
def list_jobs(
    status: str | None = None,
    limit: int = 50,
    _: None = Depends(require_api_key),
) -> list[dict[str, Any]]:
    store = JobStore(DEFAULT_DB)
    with store._connect() as conn:
        if status:
            rows = conn.execute(
                """
                SELECT job_id, title, company, status, ats, apply_url,
                       resume_pdf_path, applied_at, first_seen_at, notes
                FROM jobs
                WHERE status = ?
                ORDER BY COALESCE(applied_at, first_seen_at) DESC
                LIMIT ?
                """,
                (status, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT job_id, title, company, status, ats, apply_url,
                       resume_pdf_path, applied_at, first_seen_at, notes
                FROM jobs
                ORDER BY COALESCE(applied_at, first_seen_at) DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/v1/jobs/{job_id}/applied")
def mark_applied(
    job_id: str,
    payload: MarkAppliedPayload,
    _: None = Depends(require_api_key),
) -> dict[str, str]:
    store = JobStore(DEFAULT_DB)
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    store.mark_applied(job_id, notes=payload.notes, resume_pdf_path=payload.resume_path)
    return {"status": "ok", "job_id": job_id}


@app.post("/api/v1/jobs/{job_id}/skipped")
def mark_skipped(
    job_id: str,
    payload: MarkSkippedPayload,
    _: None = Depends(require_api_key),
) -> dict[str, str]:
    store = JobStore(DEFAULT_DB)
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    store.mark_skipped(job_id, payload.reason)
    return {"status": "ok", "job_id": job_id}


@app.get("/api/v1/config")
def get_config(_: None = Depends(require_api_key)) -> dict[str, Any]:
    return load_json(DEFAULT_CONFIG)


@app.get("/api/v1/profile")
def get_profile(_: None = Depends(require_api_key)) -> dict[str, Any]:
    return load_json(DEFAULT_PROFILE)