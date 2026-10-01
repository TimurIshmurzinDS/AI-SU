"""Runtime build identity exposed by health endpoints."""
from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=1)
def runtime_build() -> dict[str, str]:
    configured = os.getenv("APP_BUILD_SHA", "").strip()
    if configured:
        commit = configured
        source = "APP_BUILD_SHA"
    else:
        try:
            commit = subprocess.run(
                ["git", "rev-parse", "HEAD"], cwd=ROOT, check=True,
                capture_output=True, text=True, timeout=2,
            ).stdout.strip()
            source = "git"
        except (OSError, subprocess.SubprocessError):
            commit = "unknown"
            source = "unavailable"
    return {
        "git_commit": commit,
        "build_id": os.getenv("APP_BUILD_ID", commit[:12] if commit != "unknown" else "unknown"),
        "build_source": source,
    }
