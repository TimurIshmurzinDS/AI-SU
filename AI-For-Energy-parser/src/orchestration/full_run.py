from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import uuid

from contextlib import AbstractContextManager
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal


StageStatus = Literal[
    "SUCCESS",
    "FAILED",
    "SKIPPED",
]


@dataclass
class RunStage:
    name: str
    command: list[str]

    status: StageStatus = "SKIPPED"

    return_code: int | None = None

    duration_seconds: float = 0.0

    attempts: int = 0

    timed_out: bool = False

    error: str | None = None


@dataclass
class FullRunResult:
    run_id: str
    mode: str

    source: str | None
    changed_only: bool

    started_at: str
    finished_at: str | None = None

    hostname: str = ""
    pid: int = 0

    stage_timeout_seconds: int = 0
    retries: int = 0
    retry_backoff_seconds: float = 0.0

    stages: list[RunStage] = field(
        default_factory=list
    )

    succeeded: int = 0
    failed: int = 0
    skipped: int = 0

    domain_writes_requested: bool = False

    report_path: str | None = None
    log_path: str | None = None


def now_iso() -> str:
    return datetime.now(
        timezone.utc
    ).isoformat()


# ============================================================
# PROCESS LOCK
# ============================================================


class PipelineAlreadyRunningError(
    RuntimeError
):
    pass


class RunLock(AbstractContextManager):
    """
    Cross-platform process lock.

    The OS owns the actual lock, therefore it is released
    automatically when the Python process exits or crashes.

    Windows: msvcrt.locking
    Unix:    fcntl.flock
    """

    def __init__(
        self,
        path: str | Path = (
            "storage/orchestration/run-full.lock"
        ),
    ):
        self.path = Path(path)
        self.handle = None

    def __enter__(self):
        self.path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.handle = self.path.open(
            "a+b"
        )

        self.handle.seek(
            0,
            os.SEEK_END,
        )

        if self.handle.tell() == 0:
            self.handle.write(b"0")
            self.handle.flush()

        self.handle.seek(0)

        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(
                    self.handle.fileno(),
                    msvcrt.LK_NBLCK,
                    1,
                )

            else:
                import fcntl

                fcntl.flock(
                    self.handle.fileno(),
                    fcntl.LOCK_EX
                    | fcntl.LOCK_NB,
                )

        except (OSError, BlockingIOError):
            self.handle.close()
            self.handle = None

            raise PipelineAlreadyRunningError(
                "Another run-full process "
                "is already running."
            )

        metadata = {
            "pid": os.getpid(),
            "hostname": socket.gethostname(),
            "started_at": now_iso(),
        }

        payload = json.dumps(
            metadata,
            ensure_ascii=False,
        ).encode("utf-8")

        self.handle.seek(0)
        self.handle.truncate()
        self.handle.write(payload)
        self.handle.flush()

        return self

    def __exit__(
        self,
        exc_type,
        exc,
        tb,
    ):
        if self.handle is None:
            return False

        try:
            self.handle.seek(0)

            if os.name == "nt":
                import msvcrt

                try:
                    msvcrt.locking(
                        self.handle.fileno(),
                        msvcrt.LK_UNLCK,
                        1,
                    )
                except OSError:
                    pass

            else:
                import fcntl

                try:
                    fcntl.flock(
                        self.handle.fileno(),
                        fcntl.LOCK_UN,
                    )
                except OSError:
                    pass

        finally:
            self.handle.close()
            self.handle = None

        return False


# ============================================================
# LOGGING
# ============================================================


class RunLogger:
    def __init__(
        self,
        run_id: str,
    ):
        directory = Path(
            "storage/orchestration/logs"
        )

        directory.mkdir(
            parents=True,
            exist_ok=True,
        )

        self.path = (
            directory
            / f"{run_id}.jsonl"
        )

    def emit(
        self,
        event: str,
        **fields,
    ):
        payload = {
            "timestamp": now_iso(),
            "event": event,
            **fields,
        }

        with self.path.open(
            "a",
            encoding="utf-8",
        ) as handle:
            handle.write(
                json.dumps(
                    payload,
                    ensure_ascii=False,
                    default=str,
                )
                + "\n"
            )


# ============================================================
# PLAN
# ============================================================


def _cli_command(
    command: str,
    *args: str,
) -> list[str]:
    return [
        sys.executable,
        "-m",
        "src.cli",
        command,
        *args,
    ]


def build_plan(
    *,
    apply: bool,
    source: str | None,
    changed_only: bool,
) -> list[RunStage]:
    """
    V14.1 keeps V14.0.1 incremental semantics.

    Legacy web-project is intentionally NOT part
    of recurring run-full execution.
    """

    apply_flag = (
        ["--apply"]
        if apply
        else []
    )

    stages: list[RunStage] = []

    if source is None and not changed_only:
        stages.append(
            RunStage(
                name="source-registry-ingestion",
                command=[
                    sys.executable,
                    "-m",
                    "src.orchestration.registry_ingest",
                    *apply_flag,
                ],
            )
        )

    if source:
        stages.append(
            RunStage(
                name=f"crawl:{source}",
                command=_cli_command(
                    "crawl-web",
                    source,
                    "--max-depth",
                    "1",
                    "--max-pages",
                    "15",
                    "--max-resources",
                    "100",
                ),
            )
        )

        stages.append(
            RunStage(
                name=f"harvest:{source}",
                command=_cli_command(
                    "harvest-web",
                    source,
                    "--max-depth",
                    "0",
                    "--max-pages",
                    "1",
                    "--max-resources",
                    "30",
                    "--kind",
                    "page_snapshot",
                    "--kind",
                    "file",
                ),
            )
        )

    stages.append(
        RunStage(
            name="web-refresh-project",
            command=_cli_command(
                "web-refresh-project",
                *apply_flag,
                *(["--no-snapshots"] if changed_only else []),
            ),
        )
    )

    if not changed_only:
        stages.append(
            RunStage(
                name="web-assets-run",
                command=_cli_command(
                    "web-assets-run",
                    *apply_flag,
                ),
            )
        )

        stages.append(
            RunStage(
                name="promote-web-assets",
                command=_cli_command(
                    "promote-web-assets",
                    *apply_flag,
                ),
            )
        )

    stages.append(
        RunStage(
            name="web-relations-canonical",
            command=_cli_command(
                "web-relations-canonical",
                *apply_flag,
                *(["--offline"] if changed_only else []),
            ),
        )
    )

    stages.append(
        RunStage(
            name="web-relations-graph",
            command=_cli_command(
                "web-relations-graph",
                *apply_flag,
            ),
        )
    )

    if source is None:
        stages.append(
            RunStage(
                name="ile-balkhash-scope-finalize",
                command=[
                    sys.executable,
                    "-m",
                    "src.scope.hydro_scope_finalize",
                    *apply_flag,
                ],
            )
        )

    if apply and source is None:
        stages.append(
            RunStage(
                name="graph-load-global",
                command=_cli_command("graph-load"),
            )
        )

    return stages


# ============================================================
# RETRY POLICY
# ============================================================


def stage_is_retryable(
    stage: RunStage,
) -> bool:
    """
    All recurring stages are designed to be idempotent.

    This allows retry after transient process/network
    failures without destructive recovery.
    """

    return (
        stage.name.startswith("crawl:")
        or stage.name.startswith("harvest:")
        or stage.name
        in {
            "web-refresh-project",
            "web-assets-run",
            "promote-web-assets",
            "web-relations-canonical",
            "web-relations-graph",
        }
    )


def _display_command(
    command: list[str],
) -> str:
    values = []

    for item in command:
        item = str(item)

        if " " in item:
            values.append(
                f'"{item}"'
            )

        else:
            values.append(item)

    return " ".join(values)


def execute_stage(
    stage: RunStage,
    *,
    timeout_seconds: int,
    retries: int,
    retry_backoff_seconds: float,
    logger: RunLogger,
) -> RunStage:

    max_attempts = (
        1
        + (
            retries
            if stage_is_retryable(stage)
            else 0
        )
    )

    started_total = (
        time.perf_counter()
    )

    for attempt in range(
        1,
        max_attempts + 1,
    ):
        stage.attempts = attempt

        print()
        print("=" * 78)

        print(
            f"[V14.1] STAGE: "
            f"{stage.name}"
        )

        if max_attempts > 1:
            print(
                f"[ATTEMPT] "
                f"{attempt}/{max_attempts}"
            )

        print(
            "[CMD] "
            + _display_command(
                stage.command
            )
        )

        print("=" * 78)

        logger.emit(
            "stage_started",
            stage=stage.name,
            attempt=attempt,
            max_attempts=max_attempts,
            command=stage.command,
        )

        started_attempt = (
            time.perf_counter()
        )

        try:
            completed = subprocess.run(
                stage.command,
                check=False,
                timeout=(
                    timeout_seconds
                    if timeout_seconds > 0
                    else None
                ),
            )

            stage.return_code = (
                completed.returncode
            )

            if completed.returncode == 0:
                stage.status = "SUCCESS"
                stage.error = None

                logger.emit(
                    "stage_succeeded",
                    stage=stage.name,
                    attempt=attempt,
                    return_code=(
                        completed.returncode
                    ),
                    duration_seconds=round(
                        time.perf_counter()
                        - started_attempt,
                        3,
                    ),
                )

                break

            stage.status = "FAILED"

            stage.error = (
                "Command returned exit code "
                f"{completed.returncode}"
            )

        except subprocess.TimeoutExpired:
            stage.status = "FAILED"
            stage.timed_out = True
            stage.return_code = None

            stage.error = (
                "Stage exceeded timeout "
                f"of {timeout_seconds}s"
            )

        except KeyboardInterrupt:
            stage.status = "FAILED"
            stage.error = (
                "Interrupted by user"
            )

            logger.emit(
                "stage_interrupted",
                stage=stage.name,
                attempt=attempt,
            )

            raise

        except Exception as exc:
            stage.status = "FAILED"

            stage.error = (
                f"{type(exc).__name__}: "
                f"{exc}"
            )

        logger.emit(
            "stage_failed",
            stage=stage.name,
            attempt=attempt,
            return_code=(
                stage.return_code
            ),
            timed_out=(
                stage.timed_out
            ),
            error=stage.error,
            duration_seconds=round(
                time.perf_counter()
                - started_attempt,
                3,
            ),
        )

        if attempt >= max_attempts:
            break

        delay = (
            retry_backoff_seconds
            * attempt
        )

        print(
            f"[RETRY] {stage.name} "
            f"in {delay:.1f}s"
        )

        logger.emit(
            "stage_retry_scheduled",
            stage=stage.name,
            attempt=attempt,
            delay_seconds=delay,
        )

        time.sleep(delay)

    stage.duration_seconds = round(
        time.perf_counter()
        - started_total,
        3,
    )

    return stage


# ============================================================
# REPORT
# ============================================================


def _save_report(
    result: FullRunResult,
) -> str:
    root = Path(
        "storage/orchestration/runs"
    )

    root.mkdir(
        parents=True,
        exist_ok=True,
    )

    path = (
        root
        / f"{result.run_id}.json"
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
            default=str,
        ),
        encoding="utf-8",
    )

    latest = (
        Path("storage/orchestration")
        / "latest.json"
    )

    latest.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    latest.write_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )

    return str(path)


# ============================================================
# RUN
# ============================================================


def run_full(
    *,
    apply: bool = False,
    source: str | None = None,
    changed_only: bool = False,
    stage_timeout_seconds: int = 900,
    retries: int = 2,
    retry_backoff_seconds: float = 3.0,
    use_lock: bool = True,
) -> FullRunResult:

    run_id = (
        "full_"
        + uuid.uuid4().hex
    )

    logger = RunLogger(
        run_id
    )

    result = FullRunResult(
        run_id=run_id,
        mode=(
            "APPLY"
            if apply
            else "DRY_RUN"
        ),
        source=source,
        changed_only=changed_only,
        started_at=now_iso(),
        hostname=socket.gethostname(),
        pid=os.getpid(),
        stage_timeout_seconds=(
            stage_timeout_seconds
        ),
        retries=retries,
        retry_backoff_seconds=(
            retry_backoff_seconds
        ),
        domain_writes_requested=apply,
        log_path=str(logger.path),
    )

    result.stages = build_plan(
        apply=apply,
        source=source,
        changed_only=changed_only,
    )

    logger.emit(
        "run_started",
        run_id=result.run_id,
        mode=result.mode,
        source=result.source,
        changed_only=result.changed_only,
        hostname=result.hostname,
        pid=result.pid,
        stage_count=len(
            result.stages
        ),
    )

    print()
    print(
        "V14.1 Production Pipeline"
    )

    print(
        f"run_id       : {run_id}"
    )

    print(
        f"mode         : "
        f"{result.mode}"
    )

    print(
        f"source       : "
        f"{source or 'ALL'}"
    )

    print(
        f"changed_only : "
        f"{changed_only}"
    )

    print(
        f"stages       : "
        f"{len(result.stages)}"
    )

    print(
        f"timeout      : "
        f"{stage_timeout_seconds}s"
    )

    print(
        f"retries      : "
        f"{retries}"
    )

    print(
        f"log          : "
        f"{logger.path}"
    )

    lock_context = (
        RunLock()
        if use_lock
        else _NullLock()
    )

    try:
        with lock_context:
            logger.emit(
                "lock_acquired",
                enabled=use_lock,
            )

            for stage in result.stages:
                try:
                    execute_stage(
                        stage,
                        timeout_seconds=(
                            stage_timeout_seconds
                        ),
                        retries=retries,
                        retry_backoff_seconds=(
                            retry_backoff_seconds
                        ),
                        logger=logger,
                    )

                except KeyboardInterrupt:
                    print()
                    print(
                        "[INTERRUPTED] "
                        "Full run stopped."
                    )

                    break

                if (
                    stage.status
                    == "SUCCESS"
                ):
                    print(
                        f"[OK] "
                        f"{stage.name} "
                        f"("
                        f"{stage.duration_seconds}"
                        f"s, "
                        f"attempts="
                        f"{stage.attempts}"
                        f")"
                    )

                else:
                    print(
                        f"[FAILED] "
                        f"{stage.name}: "
                        f"{stage.error}"
                    )

                    print(
                        "[CONTINUE] "
                        "Failure isolated; "
                        "remaining stages "
                        "continue."
                    )

    except PipelineAlreadyRunningError as exc:
        logger.emit(
            "lock_failed",
            error=str(exc),
        )

        result.failed = 1
        result.finished_at = now_iso()

        result.report_path = (
            _save_report(result)
        )

        print()
        print(
            "[LOCKED] "
            + str(exc)
        )

        return result

    result.succeeded = sum(
        1
        for x in result.stages
        if x.status == "SUCCESS"
    )

    result.failed = sum(
        1
        for x in result.stages
        if x.status == "FAILED"
    )

    result.skipped = sum(
        1
        for x in result.stages
        if x.status == "SKIPPED"
    )

    result.finished_at = (
        now_iso()
    )

    result.report_path = (
        _save_report(result)
    )

    logger.emit(
        "run_finished",
        run_id=result.run_id,
        succeeded=result.succeeded,
        failed=result.failed,
        skipped=result.skipped,
        report_path=(
            result.report_path
        ),
    )

    print()
    print("=" * 78)

    print(
        "V14.1 FULL RUN SUMMARY"
    )

    print("=" * 78)

    print(
        f"mode      : "
        f"{result.mode}"
    )

    print(
        f"source    : "
        f"{source or 'ALL'}"
    )

    print(
        f"success   : "
        f"{result.succeeded}"
    )

    print(
        f"failed    : "
        f"{result.failed}"
    )

    print(
        f"skipped   : "
        f"{result.skipped}"
    )

    print(
        f"report    : "
        f"{result.report_path}"
    )

    print(
        f"log       : "
        f"{result.log_path}"
    )

    print()

    for stage in result.stages:
        print(
            f"{stage.status:7} "
            f"{stage.duration_seconds:8.3f}s "
            f"attempts={stage.attempts:<2} "
            f"{stage.name}"
        )

    if not apply:
        print()
        print(
            "[DRY_RUN] No --apply "
            "flag forwarded to "
            "mutating stages."
        )

    if result.failed:
        print()
        print(
            "[WARN] One or more "
            "stages failed."
        )

    return result


class _NullLock(AbstractContextManager):
    def __enter__(self):
        return self

    def __exit__(
        self,
        exc_type,
        exc,
        tb,
    ):
        return False
