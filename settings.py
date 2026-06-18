"""Runtime paths — overridable via environment for Docker/portability."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).parent.resolve()
DATA_DIR = Path(os.environ.get("HCM_DATA_DIR", ROOT / "data")).resolve()
DEFAULT_CONFIG = Path(os.environ.get("HCM_CONFIG", ROOT / "config.json")).resolve()
DEFAULT_PROFILE = Path(os.environ.get("HCM_PROFILE", ROOT / "profile.json")).resolve()
DEFAULT_DB = Path(os.environ.get("HCM_DB", DATA_DIR / "jobs.db")).resolve()
RESUME_DIR = Path(os.environ.get("HCM_RESUME_DIR", ROOT.parent / "resume")).resolve()


def apply_runtime_paths(config: dict) -> dict:
    """Patch config paths from environment so the same JSON works everywhere."""
    resume_cfg = config.setdefault("resume", {})
    if os.environ.get("HCM_RESUME_DIR"):
        resume_cfg["resume_dir"] = str(RESUME_DIR)
    if os.environ.get("HCM_DATA_DIR"):
        resume_cfg["output_dir"] = str(DATA_DIR / "resumes")

    notify_cfg = config.setdefault("notify", {})
    if os.environ.get("HCM_DISABLE_MACOS_NOTIFY", "").lower() in {"1", "true", "yes"}:
        notify_cfg["macos_notifications"] = False

    return config