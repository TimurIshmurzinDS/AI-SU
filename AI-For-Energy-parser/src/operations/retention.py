from __future__ import annotations

import os

from dataclasses import (
    dataclass,
    field,
)

from datetime import (
    datetime,
    timedelta,
    timezone,
)

from pathlib import Path


@dataclass
class CleanupItem:
    path: str
    age_days: float
    category: str
    deleted: bool = False


@dataclass
class CleanupResult:
    apply: bool

    scanned: int = 0
    eligible: int = 0
    deleted: int = 0

    items: list[CleanupItem] = field(
        default_factory=list
    )


PROTECTED_FILENAMES = {
    "latest.json",
    "state.json",
    "relations.jsonl",
    "assertions.jsonl",
}


def _age_days(
    path: Path,
) -> float:

    modified = datetime.fromtimestamp(
        path.stat().st_mtime,
        tz=timezone.utc,
    )

    delta = (
        datetime.now(timezone.utc)
        - modified
    )

    return (
        delta.total_seconds()
        / 86400.0
    )


def _collect_files(
    root: Path,
    pattern: str,
    category: str,
):
    if not root.exists():
        return []

    rows = []

    for path in root.glob(pattern):
        if not path.is_file():
            continue

        if (
            path.name
            in PROTECTED_FILENAMES
        ):
            continue

        rows.append(
            (
                path,
                category,
            )
        )

    return rows


def discover_cleanup_candidates(
    *,
    orchestration_days: int = 30,
    backup_days: int = 60,
) -> list[CleanupItem]:

    candidates = []

    sources = []

    sources.extend(
        _collect_files(
            Path(
                "storage/orchestration/runs"
            ),
            "*.json",
            "orchestration_run",
        )
    )

    sources.extend(
        _collect_files(
            Path(
                "storage/orchestration/logs"
            ),
            "*.jsonl",
            "orchestration_log",
        )
    )

    sources.extend(
        _collect_files(
            Path(
                "storage/orchestration/scheduled"
            ),
            "*.json",
            "scheduled_report",
        )
    )

    semantic = Path(
        "storage/canonical/semantic"
    )

    if semantic.exists():
        for path in semantic.glob(
            "*_before_*.jsonl"
        ):
            if path.is_file():
                sources.append(
                    (
                        path,
                        "canonical_backup",
                    )
                )

    for path, category in sources:

        try:
            age = _age_days(
                path
            )

        except OSError:
            continue

        threshold = (
            backup_days
            if category
            == "canonical_backup"
            else orchestration_days
        )

        if age < threshold:
            continue

        candidates.append(
            CleanupItem(
                path=str(path),
                age_days=round(
                    age,
                    2,
                ),
                category=category,
            )
        )

    candidates.sort(
        key=lambda row: (
            row.category,
            -row.age_days,
            row.path,
        )
    )

    return candidates


def run_cleanup(
    *,
    apply: bool = False,
    orchestration_days: int = 30,
    backup_days: int = 60,
) -> CleanupResult:

    candidates = (
        discover_cleanup_candidates(
            orchestration_days=(
                orchestration_days
            ),
            backup_days=(
                backup_days
            ),
        )
    )

    result = CleanupResult(
        apply=apply,
        scanned=len(
            candidates
        ),
        eligible=len(
            candidates
        ),
        items=candidates,
    )

    if not apply:
        return result

    for item in result.items:

        path = Path(
            item.path
        )

        # Last safety barrier.
        if (
            path.name
            in PROTECTED_FILENAMES
        ):
            continue

        try:
            path.unlink(
                missing_ok=True
            )

            item.deleted = True

            result.deleted += 1

        except OSError:
            item.deleted = False

    return result
