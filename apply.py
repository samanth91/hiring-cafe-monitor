"""Playwright-based application assist for common ATS platforms."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fetcher import detect_ats


@dataclass
class ApplyResult:
    job_id: str
    ats: str
    result: str
    details: str


class JobApplier:
    def __init__(self, profile: dict[str, Any], config: dict[str, Any]) -> None:
        self.profile = profile
        self.config = config
        self.screenshots_dir = Path(__file__).parent / "data" / "screenshots"
        self.screenshots_dir.mkdir(parents=True, exist_ok=True)

    def apply(self, job: dict[str, Any]) -> ApplyResult:
        ats = detect_ats(job["apply_url"])
        supported = set(self.config.get("supported_ats") or [])
        if ats not in supported:
            return ApplyResult(
                job_id=job["job_id"],
                ats=ats,
                result="skipped",
                details=f"ATS '{ats}' is not enabled in config.apply.supported_ats",
            )

        dry_run = bool(self.config.get("dry_run", True))
        if dry_run:
            return ApplyResult(
                job_id=job["job_id"],
                ats=ats,
                result="dry_run",
                details=f"Would attempt application at {job['apply_url']}",
            )

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            return ApplyResult(
                job_id=job["job_id"],
                ats=ats,
                result="error",
                details=f"Playwright not installed: {exc}",
            )

        handlers = {
            "greenhouse": self._apply_greenhouse,
            "lever": self._apply_lever,
            "ashby": self._apply_ashby,
        }
        handler = handlers.get(ats)
        if not handler:
            return ApplyResult(
                job_id=job["job_id"],
                ats=ats,
                result="skipped",
                details=f"No handler implemented for ATS '{ats}'",
            )

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(
                headless=bool(self.config.get("headless", False))
            )
            context = browser.new_context()
            page = context.new_page()
            try:
                return handler(page, job)
            except Exception as exc:
                screenshot = self.screenshots_dir / f"{job['job_id']}-error.png"
                page.screenshot(path=str(screenshot), full_page=True)
                return ApplyResult(
                    job_id=job["job_id"],
                    ats=ats,
                    result="error",
                    details=f"{exc} (screenshot: {screenshot})",
                )
            finally:
                browser.close()

    def _fill_if_present(self, page, selectors: list[str], value: str) -> bool:
        for selector in selectors:
            locator = page.locator(selector)
            if locator.count() == 0:
                continue
            try:
                locator.first.fill(value, timeout=2000)
                return True
            except Exception:
                continue
        return False

    def _upload_if_present(self, page, selectors: list[str], file_path: Path) -> bool:
        if not file_path.exists():
            return False
        for selector in selectors:
            locator = page.locator(selector)
            if locator.count() == 0:
                continue
            try:
                locator.first.set_input_files(str(file_path), timeout=3000)
                return True
            except Exception:
                continue
        return False

    def _apply_greenhouse(self, page, job: dict[str, Any]) -> ApplyResult:
        page.goto(job["apply_url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)

        filled = []
        filled.append(
            self._fill_if_present(
                page,
                [
                    "input[name='first_name']",
                    "#first_name",
                    "input[autocomplete='given-name']",
                ],
                self.profile["first_name"],
            )
        )
        filled.append(
            self._fill_if_present(
                page,
                [
                    "input[name='last_name']",
                    "#last_name",
                    "input[autocomplete='family-name']",
                ],
                self.profile["last_name"],
            )
        )
        filled.append(
            self._fill_if_present(
                page,
                ["input[name='email']", "#email", "input[type='email']"],
                self.profile["email"],
            )
        )
        filled.append(
            self._fill_if_present(
                page,
                ["input[name='phone']", "#phone", "input[type='tel']"],
                self.profile.get("phone", ""),
            )
        )

        if self.profile.get("linkedin_url"):
            self._fill_if_present(
                page,
                ["input[name*='linkedin' i]", "input[id*='linkedin' i]"],
                self.profile["linkedin_url"],
            )

        resume_path = Path(self.profile.get("resume_path", ""))
        self._upload_if_present(
            page,
            [
                "input[type='file'][name*='resume' i]",
                "input[type='file']",
            ],
            resume_path,
        )

        cover_letter = self.profile.get("cover_letter_text", "")
        if cover_letter:
            self._fill_if_present(
                page,
                [
                    "textarea[name*='cover' i]",
                    "textarea[id*='cover' i]",
                ],
                cover_letter,
            )

        screenshot = self.screenshots_dir / f"{job['job_id']}-greenhouse.png"
        page.screenshot(path=str(screenshot), full_page=True)

        if self.config.get("pause_before_submit", True):
            return ApplyResult(
                job_id=job["job_id"],
                ats="greenhouse",
                result="ready_for_review",
                details=(
                    f"Filled Greenhouse form for review. Screenshot: {screenshot}. "
                    "Submit manually after verifying fields."
                ),
            )

        submit = page.locator("input[type='submit'], button[type='submit']").first
        if submit.count() == 0:
            return ApplyResult(
                job_id=job["job_id"],
                ats="greenhouse",
                result="error",
                details="Could not find submit button on Greenhouse form",
            )

        submit.click()
        page.wait_for_timeout(3000)
        body = page.content().lower()
        if any(token in body for token in ("thank you", "application submitted", "received your application")):
            return ApplyResult(
                job_id=job["job_id"],
                ats="greenhouse",
                result="submitted",
                details="Greenhouse application submitted",
            )

        return ApplyResult(
            job_id=job["job_id"],
            ats="greenhouse",
            result="ready_for_review",
            details=f"Submitted click performed; verify outcome. Screenshot: {screenshot}",
        )

    def _apply_lever(self, page, job: dict[str, Any]) -> ApplyResult:
        page.goto(job["apply_url"], wait_until="domcontentloaded", timeout=60000)
        apply_link = page.locator("a.postings-btn, a:has-text('Apply')")
        if apply_link.count():
            apply_link.first.click()
            page.wait_for_timeout(1000)

        self._fill_if_present(page, ["input[name='name']"], f"{self.profile['first_name']} {self.profile['last_name']}")
        self._fill_if_present(page, ["input[name='email']"], self.profile["email"])
        self._fill_if_present(page, ["input[name='phone']"], self.profile.get("phone", ""))

        resume_path = Path(self.profile.get("resume_path", ""))
        self._upload_if_present(page, ["input[type='file']"], resume_path)

        screenshot = self.screenshots_dir / f"{job['job_id']}-lever.png"
        page.screenshot(path=str(screenshot), full_page=True)

        return ApplyResult(
            job_id=job["job_id"],
            ats="lever",
            result="ready_for_review",
            details=f"Lever form prefilled. Review and submit manually. Screenshot: {screenshot}",
        )

    def _apply_ashby(self, page, job: dict[str, Any]) -> ApplyResult:
        page.goto(job["apply_url"], wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(1500)

        self._fill_if_present(page, ["input[name='firstName']", "input[name='first_name']"], self.profile["first_name"])
        self._fill_if_present(page, ["input[name='lastName']", "input[name='last_name']"], self.profile["last_name"])
        self._fill_if_present(page, ["input[name='email']", "input[type='email']"], self.profile["email"])
        self._fill_if_present(page, ["input[name='phone']", "input[type='tel']"], self.profile.get("phone", ""))

        resume_path = Path(self.profile.get("resume_path", ""))
        self._upload_if_present(page, ["input[type='file']"], resume_path)

        screenshot = self.screenshots_dir / f"{job['job_id']}-ashby.png"
        page.screenshot(path=str(screenshot), full_page=True)

        return ApplyResult(
            job_id=job["job_id"],
            ats="ashby",
            result="ready_for_review",
            details=f"Ashby form prefilled. Review and submit manually. Screenshot: {screenshot}",
        )