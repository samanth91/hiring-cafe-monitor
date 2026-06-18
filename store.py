"""SQLite persistence for discovered and applied jobs."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fetcher import JobListing, detect_ats


class JobStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    location TEXT,
                    apply_url TEXT NOT NULL,
                    hiring_cafe_url TEXT,
                    source TEXT,
                    ats TEXT,
                    payload_json TEXT NOT NULL,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'new',
                    resume_yaml_path TEXT,
                    resume_pdf_path TEXT,
                    applied_at TEXT,
                    notes TEXT
                );

                CREATE TABLE IF NOT EXISTS apply_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL,
                    attempted_at TEXT NOT NULL,
                    ats TEXT,
                    result TEXT NOT NULL,
                    details TEXT,
                    FOREIGN KEY (job_id) REFERENCES jobs(job_id)
                );

                CREATE TABLE IF NOT EXISTS run_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ran_at TEXT NOT NULL,
                    jobs_found INTEGER NOT NULL,
                    new_jobs INTEGER NOT NULL,
                    applications_attempted INTEGER NOT NULL,
                    details TEXT
                );
                """
            )
            self._migrate_columns(conn)

    def _migrate_columns(self, conn: sqlite3.Connection) -> None:
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(jobs)").fetchall()
        }
        migrations = {
            "resume_yaml_path": "ALTER TABLE jobs ADD COLUMN resume_yaml_path TEXT",
            "resume_pdf_path": "ALTER TABLE jobs ADD COLUMN resume_pdf_path TEXT",
            "applied_at": "ALTER TABLE jobs ADD COLUMN applied_at TEXT",
            "notes": "ALTER TABLE jobs ADD COLUMN notes TEXT",
        }
        for column, statement in migrations.items():
            if column not in existing:
                conn.execute(statement)

    def upsert_job_from_dict(self, job: dict[str, Any]) -> bool:
        """Insert/update a job record from a plain dict (external postings)."""
        now = _utc_now()
        payload = job.get("payload_json") or json.dumps(job)
        if not isinstance(payload, str):
            payload = json.dumps(payload)

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT job_id FROM jobs WHERE job_id = ?",
                (job["job_id"],),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE jobs
                    SET last_seen_at = ?, payload_json = ?, apply_url = ?
                    WHERE job_id = ?
                    """,
                    (now, payload, job.get("apply_url"), job["job_id"]),
                )
                return False

            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, title, company, location, apply_url,
                    hiring_cafe_url, source, ats, payload_json,
                    first_seen_at, last_seen_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'notified')
                """,
                (
                    job["job_id"],
                    job["title"],
                    job["company"],
                    job.get("location"),
                    job.get("apply_url", ""),
                    job.get("hiring_cafe_url"),
                    "external",
                    detect_ats(job.get("apply_url", "")),
                    payload,
                    now,
                    now,
                ),
            )
            return True

    def upsert_job(self, job: JobListing) -> bool:
        """Insert a job if unseen. Returns True when the job is new."""
        now = _utc_now()
        payload = json.dumps(job.to_dict())

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT job_id FROM jobs WHERE job_id = ?",
                (job.job_id,),
            ).fetchone()

            if existing:
                conn.execute(
                    """
                    UPDATE jobs
                    SET last_seen_at = ?, payload_json = ?
                    WHERE job_id = ?
                    """,
                    (now, payload, job.job_id),
                )
                return False

            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, title, company, location, apply_url,
                    hiring_cafe_url, source, ats, payload_json,
                    first_seen_at, last_seen_at, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new')
                """,
                (
                    job.job_id,
                    job.title,
                    job.company,
                    job.location,
                    job.apply_url,
                    job.hiring_cafe_url,
                    job.source,
                    detect_ats(job.apply_url),
                    payload,
                    now,
                    now,
                ),
            )
            return True

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM jobs WHERE job_id = ?",
                (job_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_jobs_by_status(self, status: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                WHERE status = ?
                ORDER BY first_seen_at ASC
                """,
                (status,),
            ).fetchall()
            return [dict(row) for row in rows]

    def get_new_jobs(self) -> list[dict[str, Any]]:
        return self.get_jobs_by_status("new")

    def get_all_jobs(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM jobs
                ORDER BY first_seen_at ASC
                """
            ).fetchall()
            return [dict(row) for row in rows]

    def mark_notified(self, job_id: str) -> None:
        self._set_status(job_id, "notified")

    def mark_resume_ready(
        self,
        job_id: str,
        yaml_path: str,
        pdf_path: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'resume_ready',
                    resume_yaml_path = ?,
                    resume_pdf_path = ?
                WHERE job_id = ?
                """,
                (yaml_path, pdf_path, job_id),
            )

    def mark_applied(
        self,
        job_id: str,
        notes: str | None = None,
        resume_pdf_path: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = 'applied',
                    applied_at = ?,
                    notes = COALESCE(?, notes),
                    resume_pdf_path = COALESCE(?, resume_pdf_path)
                WHERE job_id = ?
                """,
                (_utc_now(), notes, resume_pdf_path, job_id),
            )
            conn.execute(
                """
                INSERT INTO apply_attempts (job_id, attempted_at, result, details)
                VALUES (?, ?, 'applied', ?)
                """,
                (job_id, _utc_now(), notes),
            )

    def mark_skipped(self, job_id: str, reason: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'skipped', notes = ? WHERE job_id = ?",
                (reason, job_id),
            )
            conn.execute(
                """
                INSERT INTO apply_attempts (job_id, attempted_at, result, details)
                VALUES (?, ?, 'skipped', ?)
                """,
                (job_id, _utc_now(), reason),
            )

    def record_apply_attempt(
        self,
        job_id: str,
        ats: str,
        result: str,
        details: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO apply_attempts (job_id, attempted_at, ats, result, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (job_id, _utc_now(), ats, result, details),
            )
            if result == "submitted":
                conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'applied', applied_at = ?
                    WHERE job_id = ?
                    """,
                    (_utc_now(), job_id),
                )
            elif result == "ready_for_review":
                conn.execute(
                    "UPDATE jobs SET status = 'ready_for_review' WHERE job_id = ?",
                    (job_id,),
                )

    def get_tracker_summary(self) -> dict[str, Any]:
        with self._connect() as conn:
            status_rows = conn.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM jobs
                GROUP BY status
                ORDER BY count DESC
                """
            ).fetchall()
            recent_applied = conn.execute(
                """
                SELECT job_id, title, company, applied_at, resume_pdf_path, notes, apply_url
                FROM jobs
                WHERE status = 'applied'
                ORDER BY applied_at DESC
                LIMIT 10
                """
            ).fetchall()
            ready = conn.execute(
                """
                SELECT job_id, title, company, resume_pdf_path, apply_url
                FROM jobs
                WHERE status = 'resume_ready'
                ORDER BY last_seen_at DESC
                LIMIT 10
                """
            ).fetchall()

        return {
            "status_counts": {row["status"]: row["count"] for row in status_rows},
            "recent_applied": [dict(row) for row in recent_applied],
            "resume_ready": [dict(row) for row in ready],
        }

    def log_run(
        self,
        jobs_found: int,
        new_jobs: int,
        applications_attempted: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO run_log (ran_at, jobs_found, new_jobs, applications_attempted, details)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    _utc_now(),
                    jobs_found,
                    new_jobs,
                    applications_attempted,
                    json.dumps(details or {}),
                ),
            )

    def _set_status(self, job_id: str, status: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = ? WHERE job_id = ?",
                (status, job_id),
            )


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()