#!/usr/bin/env python3
"""Monitor hiring.cafe for new jobs and optionally assist with applications."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from fetcher import detect_ats
from orchestrator import (
    ExternalJobRequest,
    apply_to_ready_jobs,
    load_json,
    prepare_resume_for_jobs,
    process_external_job,
    run_pipeline,
)
from settings import (
    DEFAULT_CONFIG,
    DEFAULT_DB,
    DEFAULT_PROFILE,
    apply_runtime_paths,
)
from store import JobStore


def run_once(config_path: Path, profile_path: Path, db_path: Path) -> int:
    result = run_pipeline(
        config_path,
        profile_path,
        db_path,
        {
            "steps": {
                "fetch": True,
                "notify": True,
                "prepare_resumes": True,
                "prepare_all_jobs": False,
                "apply": True,
                "external_jobs": False,
            }
        },
    )
    fetch_step = result.get("steps", {}).get("fetch", {})
    new_jobs = fetch_step.get("new_jobs", [])
    print(f"Checked {fetch_step.get('jobs_found', 0)} jobs, found {len(new_jobs)} new.")
    for job in new_jobs:
        print(f"  - {job['title']} @ {job['company']} ({job['ats']})")
        print(f"    Apply: {job['apply_url']}")
    return 0 if result.get("success") else 1


def cmd_apply(config_path: Path, profile_path: Path, db_path: Path) -> int:
    config = apply_runtime_paths(load_json(config_path))
    profile = load_json(profile_path)
    store = JobStore(db_path)
    ready = store.get_jobs_by_status("resume_ready")
    supported = set(config.get("apply", {}).get("supported_ats") or [])
    eligible = [
        j for j in ready
        if (j.get("ats") or detect_ats(j.get("apply_url", ""))).lower() in supported
    ]
    print(f"Applying to {len(eligible)} supported jobs (Greenhouse/Lever/Ashby)...")
    results = apply_to_ready_jobs(store, config, profile)
    for item in results:
        print(
            f"[apply] {item['title']} @ {item['company']}: "
            f"{item['result']} - {item['details']}"
        )
    print(f"\nDone. {len(results)} application forms prefilled. Review screenshots in data/screenshots/")
    return 0


def cmd_pipeline(config_path: Path, profile_path: Path, db_path: Path) -> int:
    print("=== Running full pipeline ===")
    result = run_pipeline(config_path, profile_path, db_path)
    if not result.get("success"):
        print(f"Pipeline failed: {result.get('error')}", file=sys.stderr)
        return 1
    fetch_step = result.get("steps", {}).get("fetch", {})
    resume_step = result.get("steps", {}).get("prepare_resumes", {})
    apply_step = result.get("steps", {}).get("apply", {})
    print(f"Fetched: {fetch_step.get('jobs_found', 0)} jobs, {len(fetch_step.get('new_jobs', []))} new")
    print(f"Resumes: {resume_step.get('prepared_count', 0)} prepared")
    print(f"Apply: {apply_step.get('attempted_count', 0)} forms prefilled")
    print("\n=== Pipeline complete ===")
    return 0


def cmd_prepare_external(
    config_path: Path,
    db_path: Path,
    *,
    url: str,
    company: str,
    title: str | None,
) -> int:
    config = apply_runtime_paths(load_json(config_path))
    resume_cfg = config.get("resume", {})
    if not resume_cfg.get("enabled"):
        print("Resume generation is disabled.")
        return 1

    store = JobStore(db_path)
    outcome = process_external_job(
        store,
        resume_cfg,
        ExternalJobRequest(url=url, company=company, title=title),
    )
    if outcome.get("status") == "ok":
        print(f"\nATS Score: {outcome.get('ats_score', 'n/a')}%")
        print(f"Resume: {outcome.get('pdf_path')}")
        return 0
    print(f"Failed: {outcome.get('error')}", file=sys.stderr)
    return 1


def cmd_prepare_resume(
    config_path: Path,
    db_path: Path,
    *,
    job_id: str | None,
    status: str | None,
    all_jobs: bool,
) -> int:
    config = apply_runtime_paths(load_json(config_path))
    resume_cfg = config.get("resume", {})
    if not resume_cfg.get("enabled"):
        print("Resume generation is disabled. Set resume.enabled=true in config.json.")
        return 1

    store = JobStore(db_path)
    if job_id:
        job = store.get_job(job_id)
        if not job:
            print(f"Job not found: {job_id}", file=sys.stderr)
            return 1
        jobs = [job]
    elif all_jobs:
        jobs = store.get_all_jobs()
    elif status:
        jobs = store.get_jobs_by_status(status)
    else:
        jobs = store.get_jobs_by_status("notified")

    if not jobs:
        print("No jobs matched for resume preparation.")
        return 0

    prepared, failed = prepare_resume_for_jobs(store, jobs, resume_cfg)
    for item in prepared:
        ats_note = f" ATS:{item['ats_score']}%" if item.get("ats_score") else ""
        print(
            f"[resume] {item['title']} @ {item['company']} "
            f"({item['template']}{ats_note}) -> {item['pdf_path']}"
        )
    for item in failed:
        print(
            f"[resume] Failed for {item.get('title')} @ {item.get('company')}: {item.get('error')}",
            file=sys.stderr,
        )
    print(f"Prepared {len(prepared)} tailored resume(s).")
    return 0


def cmd_mark_applied(
    db_path: Path,
    job_id: str,
    notes: str | None,
    resume_path: str | None,
) -> int:
    store = JobStore(db_path)
    job = store.get_job(job_id)
    if not job:
        print(f"Job not found: {job_id}", file=sys.stderr)
        return 1

    store.mark_applied(job_id, notes=notes, resume_pdf_path=resume_path)
    print(f"Marked applied: {job['title']} @ {job['company']}")
    return 0


def cmd_mark_skipped(db_path: Path, job_id: str, reason: str) -> int:
    store = JobStore(db_path)
    job = store.get_job(job_id)
    if not job:
        print(f"Job not found: {job_id}", file=sys.stderr)
        return 1

    store.mark_skipped(job_id, reason)
    print(f"Marked skipped: {job['title']} @ {job['company']}")
    return 0


def cmd_tracker(db_path: Path) -> int:
    store = JobStore(db_path)
    summary = store.get_tracker_summary()

    print("Application tracker")
    print("===================")
    print("Status counts:")
    for status, count in summary["status_counts"].items():
        print(f"  {status}: {count}")

    print("\nResumes ready to apply:")
    if not summary["resume_ready"]:
        print("  (none)")
    for job in summary["resume_ready"]:
        print(f"  - {job['title']} @ {job['company']}")
        print(f"    resume: {job['resume_pdf_path']}")
        print(f"    apply:  {job['apply_url']}")

    print("\nRecently applied:")
    if not summary["recent_applied"]:
        print("  (none)")
    for job in summary["recent_applied"]:
        print(f"  - {job['applied_at']} | {job['title']} @ {job['company']}")
        if job.get("resume_pdf_path"):
            print(f"    resume: {job['resume_pdf_path']}")
        if job.get("notes"):
            print(f"    notes: {job['notes']}")
    return 0


def cmd_status(db_path: Path) -> int:
    store = JobStore(db_path)
    new_jobs = store.get_new_jobs()
    ready_jobs = store.get_jobs_by_status("resume_ready")
    print(f"Jobs waiting in 'new' status: {len(new_jobs)}")
    print(f"Jobs with tailored resumes ready: {len(ready_jobs)}")
    for job in new_jobs[:10]:
        print(f"  - {job['title']} @ {job['company']} [{job['status']}]")
    return 0


def cmd_list_recent(db_path: Path, limit: int, status: str | None) -> int:
    store = JobStore(db_path)
    with store._connect() as conn:
        if status:
            rows = conn.execute(
                """
                SELECT job_id, title, company, status, first_seen_at, applied_at,
                       resume_pdf_path, apply_url, notes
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
                SELECT job_id, title, company, status, first_seen_at, applied_at,
                       resume_pdf_path, apply_url, notes
                FROM jobs
                ORDER BY COALESCE(applied_at, first_seen_at) DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()

    for row in rows:
        stamp = row["applied_at"] or row["first_seen_at"]
        print(f"{stamp} [{row['status']}] {row['title']} @ {row['company']}")
        if row["resume_pdf_path"]:
            print(f"  resume: {row['resume_pdf_path']}")
        print(f"  apply: {row['apply_url']}")
        if row["notes"]:
            print(f"  notes: {row['notes']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Monitor hiring.cafe, tailor resumes, and track applications"
    )
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("run", help="Fetch jobs once and process new listings")
    sub.add_parser(
        "pipeline",
        help="Full workflow: fetch -> ATS-tailor resumes -> apply",
    )
    sub.add_parser(
        "apply",
        help="Prefill application forms for supported ATS jobs (Greenhouse/Lever/Ashby)",
    )
    sub.add_parser("serve", help="Start REST API server (uvicorn)")

    external = sub.add_parser(
        "prepare-external",
        help="ATS-tailor resume for an external job URL (e.g. Marriott)",
    )
    external.add_argument("--url", required=True)
    external.add_argument("--company", required=True)
    external.add_argument("--title")

    prepare = sub.add_parser(
        "prepare-resume",
        help="Generate tailored RenderCV resumes for tracked jobs",
    )
    prepare.add_argument("--job-id", help="Prepare resume for one tracked job")
    prepare.add_argument(
        "--status",
        choices=["new", "notified", "resume_ready", "applied", "skipped"],
        help="Prepare resumes for all jobs in a status",
    )
    prepare.add_argument(
        "--all",
        action="store_true",
        help="Prepare resumes for every tracked job",
    )

    mark_applied = sub.add_parser("mark-applied", help="Record that you applied to a job")
    mark_applied.add_argument("job_id")
    mark_applied.add_argument("--notes")
    mark_applied.add_argument("--resume-path")

    mark_skipped = sub.add_parser("mark-skipped", help="Skip a tracked job")
    mark_skipped.add_argument("job_id")
    mark_skipped.add_argument("--reason", required=True)

    sub.add_parser("tracker", help="Show application pipeline summary")
    sub.add_parser("status", help="Show jobs still marked as new")

    list_parser = sub.add_parser("list", help="List tracked jobs")
    list_parser.add_argument("--limit", type=int, default=20)
    list_parser.add_argument(
        "--status",
        choices=["new", "notified", "resume_ready", "applied", "skipped", "ready_for_review"],
    )

    args = parser.parse_args()
    command = args.command or "run"

    try:
        if command == "run":
            return run_once(args.config, args.profile, args.db)
        if command == "pipeline":
            return cmd_pipeline(args.config, args.profile, args.db)
        if command == "apply":
            return cmd_apply(args.config, args.profile, args.db)
        if command == "serve":
            import uvicorn

            host = os.environ.get("HCM_API_HOST", "0.0.0.0")
            port = int(os.environ.get("HCM_API_PORT", "8080"))
            uvicorn.run("api:app", host=host, port=port, reload=False)
            return 0
        if command == "prepare-external":
            return cmd_prepare_external(
                args.config,
                args.db,
                url=args.url,
                company=args.company,
                title=args.title,
            )
        if command == "prepare-resume":
            return cmd_prepare_resume(
                args.config,
                args.db,
                job_id=args.job_id,
                status=args.status,
                all_jobs=args.all,
            )
        if command == "mark-applied":
            return cmd_mark_applied(
                args.db,
                args.job_id,
                args.notes,
                args.resume_path,
            )
        if command == "mark-skipped":
            return cmd_mark_skipped(args.db, args.job_id, args.reason)
        if command == "tracker":
            return cmd_tracker(args.db)
        if command == "status":
            return cmd_status(args.db)
        if command == "list":
            return cmd_list_recent(args.db, args.limit, args.status)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())