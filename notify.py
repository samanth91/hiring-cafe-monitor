"""Desktop and browser notifications for newly discovered jobs."""

from __future__ import annotations

import shutil
import subprocess
import webbrowser
from typing import Any


def notify_macos(title: str, message: str) -> None:
    if not shutil.which("osascript"):
        return
    safe_title = title.replace('"', '\\"')
    safe_message = message.replace('"', '\\"')
    script = f'display notification "{safe_message}" with title "{safe_title}"'
    subprocess.run(["osascript", "-e", script], check=False)


def notify_new_jobs(
    jobs: list[dict[str, Any]],
    *,
    macos_notifications: bool = True,
    open_apply_links: bool = False,
    max_links_to_open: int = 5,
) -> None:
    if not jobs:
        return

    summary_lines = []
    for job in jobs[:5]:
        summary_lines.append(f"{job['title']} @ {job['company']}")

    if len(jobs) > 5:
        summary_lines.append(f"...and {len(jobs) - 5} more")

    message = "\n".join(summary_lines)

    if macos_notifications:
        notify_macos(
            title=f"{len(jobs)} new DevOps job(s)",
            message=message.replace("\n", " | "),
        )

    if open_apply_links:
        for job in jobs[:max_links_to_open]:
            webbrowser.open(job["apply_url"])