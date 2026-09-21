from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import uuid

from dataclasses import (
    asdict,
    dataclass,
    field,
)
from datetime import (
    datetime,
    timezone,
)
from pathlib import Path


EXIT_SUCCESS = 0
EXIT_PIPELINE_FAILED = 10
EXIT_ACCEPTANCE_FAILED = 20
EXIT_BOTH_FAILED = 30


@dataclass
class ScheduledJobResult:
    job_id: str

    started_at: str
    finished_at: str | None

    hostname: str

    pipeline_return_code: int | None
    acceptance_return_code: int | None

    pipeline_duration_seconds: float
    acceptance_duration_seconds: float

    exit_code: int

    report_path: str | None = None
    source_registry: list[dict] = field(default_factory=list)


def _now_iso() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat()


def build_pipeline_command(
    *,
    changed_only: bool = False,
    stage_timeout: int = 900,
    retries: int = 2,
    retry_backoff: float = 3.0,
) -> list[str]:

    command = [
        sys.executable,
        "-m",
        "src.cli",
        "run-full",
        "--apply",
        "--stage-timeout",
        str(stage_timeout),
        "--retries",
        str(retries),
        "--retry-backoff",
        str(retry_backoff),
    ]

    if changed_only:
        command.append(
            "--changed-only"
        )

    return command


def build_acceptance_command() -> list[str]:
    return [
        sys.executable,
        "-m",
        "src.cli",
        "production-check",
        "--strict",
    ]


def compute_exit_code(
    pipeline_return_code: int,
    acceptance_return_code: int,
) -> int:

    pipeline_failed = (
        pipeline_return_code != 0
    )

    acceptance_failed = (
        acceptance_return_code != 0
    )

    if (
        pipeline_failed
        and acceptance_failed
    ):
        return EXIT_BOTH_FAILED

    if pipeline_failed:
        return EXIT_PIPELINE_FAILED

    if acceptance_failed:
        return EXIT_ACCEPTANCE_FAILED

    return EXIT_SUCCESS


def _display_command(
    command: list[str],
) -> str:
    parts = []

    for value in command:
        value = str(value)

        if " " in value:
            value = f'"{value}"'

        parts.append(value)

    return " ".join(parts)


def _save_report(
    result: ScheduledJobResult,
) -> str:

    directory = Path(
        "storage/orchestration/scheduled"
    )

    directory.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = (
        directory
        / f"{result.job_id}.json"
    )

    payload = asdict(result)

    payload[
        "report_path"
    ] = str(path)

    path.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    latest = (
        directory
        / "latest.json"
    )

    latest.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    return str(path)


def _source_registry_snapshot() -> list[dict]:
    """Capture the operator-visible lifecycle state used by this run."""
    from src.sources.registry import SourceRegistry

    return [
        {
            "source_id": item["source_id"],
            "status": item["status"],
            "enabled": bool(item["enabled"]),
            "automation_policy": item.get("automation_policy", "AUTOMATED"),
            "asset_count": int(item.get("asset_count") or 0),
            "last_success": item.get("last_success"),
        }
        for item in SourceRegistry().list_sources()
    ]


def _run_production_job(
    *,
    changed_only: bool = False,
    stage_timeout: int = 900,
    retries: int = 2,
    retry_backoff: float = 3.0,
) -> ScheduledJobResult:

    job_id = (
        "scheduled_"
        + uuid.uuid4().hex
    )

    result = ScheduledJobResult(
        job_id=job_id,
        started_at=_now_iso(),
        finished_at=None,
        hostname=socket.gethostname(),
        pipeline_return_code=None,
        acceptance_return_code=None,
        pipeline_duration_seconds=0.0,
        acceptance_duration_seconds=0.0,
        exit_code=EXIT_BOTH_FAILED,
        source_registry=_source_registry_snapshot(),
    )

    pipeline_command = (
        build_pipeline_command(
            changed_only=changed_only,
            stage_timeout=stage_timeout,
            retries=retries,
            retry_backoff=retry_backoff,
        )
    )

    acceptance_command = (
        build_acceptance_command()
    )

    print()
    print(
        "V14.3 Scheduled Production Job"
    )

    print(
        f"job_id        : {job_id}"
    )

    print(
        f"changed_only  : "
        f"{changed_only}"
    )

    print(
        f"stage_timeout : "
        f"{stage_timeout}s"
    )

    print(
        f"retries       : "
        f"{retries}"
    )

    print()

    # =====================================================
    # 1. PRODUCTION PIPELINE
    # =====================================================

    print("=" * 78)

    print(
        "[V14.3] PRODUCTION PIPELINE"
    )

    print(
        "[CMD] "
        + _display_command(
            pipeline_command
        )
    )

    print("=" * 78)

    started = time.perf_counter()

    try:
        completed = subprocess.run(
            pipeline_command,
            check=False,
        )

        result.pipeline_return_code = (
            completed.returncode
        )

    except KeyboardInterrupt:
        result.pipeline_return_code = 130

        print()
        print(
            "[INTERRUPTED] Pipeline interrupted."
        )

    except Exception as exc:
        result.pipeline_return_code = 1

        print(
            "[FAILED] Could not execute "
            "production pipeline:"
        )

        print(
            f"{type(exc).__name__}: {exc}"
        )

    result.pipeline_duration_seconds = round(
        time.perf_counter()
        - started,
        3,
    )

    print()

    if result.pipeline_return_code == 0:
        print(
            "[OK] Production pipeline completed."
        )

    else:
        print(
            "[FAILED] Production pipeline "
            f"exit code = "
            f"{result.pipeline_return_code}"
        )

    # =====================================================
    # 2. ACCEPTANCE
    #
    # Always run it, even after pipeline failure.
    #
    # This gives the scheduler/operator an explicit view
    # of the resulting system health instead of hiding
    # acceptance when ingestion failed.
    # =====================================================

    print()
    print("=" * 78)

    print(
        "[V14.3] PRODUCTION ACCEPTANCE"
    )

    print(
        "[CMD] "
        + _display_command(
            acceptance_command
        )
    )

    print("=" * 78)

    started = time.perf_counter()

    try:
        completed = subprocess.run(
            acceptance_command,
            check=False,
        )

        result.acceptance_return_code = (
            completed.returncode
        )

    except KeyboardInterrupt:
        result.acceptance_return_code = 130

        print()
        print(
            "[INTERRUPTED] Acceptance interrupted."
        )

    except Exception as exc:
        result.acceptance_return_code = 1

        print(
            "[FAILED] Could not execute "
            "production acceptance:"
        )

        print(
            f"{type(exc).__name__}: {exc}"
        )

    result.acceptance_duration_seconds = round(
        time.perf_counter()
        - started,
        3,
    )

    if result.acceptance_return_code == 0:
        print()
        print(
            "[OK] Production acceptance passed."
        )

    else:
        print()
        print(
            "[FAILED] Production acceptance "
            f"exit code = "
            f"{result.acceptance_return_code}"
        )

    result.exit_code = compute_exit_code(
        int(
            result.pipeline_return_code
            or 0
        ),
        int(
            result.acceptance_return_code
            or 0
        ),
    )

    result.finished_at = (
        _now_iso()
    )

    result.report_path = (
        _save_report(
            result
        )
    )

    # =====================================================
    # SUMMARY
    # =====================================================

    print()
    print("=" * 78)

    print(
        "V14.3 SCHEDULED JOB SUMMARY"
    )

    print("=" * 78)

    print(
        f"pipeline_exit   : "
        f"{result.pipeline_return_code}"
    )

    print(
        f"acceptance_exit : "
        f"{result.acceptance_return_code}"
    )

    print(
        f"final_exit      : "
        f"{result.exit_code}"
    )

    print(
        f"pipeline_time   : "
        f"{result.pipeline_duration_seconds}s"
    )

    print(
        f"acceptance_time : "
        f"{result.acceptance_duration_seconds}s"
    )

    print(
        f"report          : "
        f"{result.report_path}"
    )

    if result.exit_code == 0:
        print()
        print(
            "[HEALTHY] Scheduled production "
            "job completed successfully."
        )

    else:
        print()
        print(
            "[UNHEALTHY] Scheduled production "
            "job requires attention."
        )

    return result


class ProductionRunner:
    """Single production entry point shared by CLI, manual UI and scheduler.

    The source-registry snapshot is persisted with every result.  Sources with
    ``EXCLUDED`` lifecycle state are inventory-only and are never converted to
    acquisition commands by this runner.
    """

    def __init__(
        self,
        *,
        changed_only: bool = False,
        stage_timeout: int = 900,
        retries: int = 2,
        retry_backoff: float = 3.0,
    ) -> None:
        self.changed_only = changed_only
        self.stage_timeout = stage_timeout
        self.retries = retries
        self.retry_backoff = retry_backoff

    def run(self) -> ScheduledJobResult:
        return _run_production_job(
            changed_only=self.changed_only,
            stage_timeout=self.stage_timeout,
            retries=self.retries,
            retry_backoff=self.retry_backoff,
        )


def run_scheduled_job(
    *,
    changed_only: bool = False,
    stage_timeout: int = 900,
    retries: int = 2,
    retry_backoff: float = 3.0,
) -> ScheduledJobResult:
    """Backward-compatible scheduler adapter for the canonical runner."""
    return ProductionRunner(
        changed_only=changed_only,
        stage_timeout=stage_timeout,
        retries=retries,
        retry_backoff=retry_backoff,
    ).run()
