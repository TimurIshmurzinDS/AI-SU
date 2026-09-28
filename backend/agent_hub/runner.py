from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

from .db import (
    create_run,
    finish_run,
    get_engine,
    get_schedule,
    mark_schedule_failed,
    mark_schedule_started,
    mark_schedule_success,
)
from .digest import create_data_digest_report
from .ingestion_report import create_ingestion_report
from backend.data_snapshot import collect_counts, publish_snapshot
from backend.source_inventory import source_inventory


ROOT = Path(__file__).resolve().parents[2]
PARSER_ROOT = ROOT / "AI-For-Energy-parser"
LOCK_ID = 92734011


def _report_source_registry() -> list[dict[str, Any]]:
    """Return the same live registry projection used by the Data Lake UI."""
    rows = source_inventory()
    return [
        {
            "source_id": row.get("source_id"),
            "name": row.get("name"),
            "wave": row.get("wave"),
            "status": row.get("status"),
        }
        for row in rows
        if row.get("source_id") and row.get("status") != "EXCLUDED"
    ]


def _tail(value: str | None, limit: int = 12000) -> str:
    value = value or ""
    return value[-limit:]


def _parser_python() -> str:
    candidates = [
        PARSER_ROOT / ".venv" / "Scripts" / "python.exe",
        PARSER_ROOT / ".venv" / "bin" / "python",
    ]

    for candidate in candidates:
        if candidate.exists():
            return str(candidate)

    # Fallback only if parser venv really does not exist.
    return sys.executable


def _parser_env() -> dict[str, str]:
    """
    Build a clean environment for the parser subprocess.

    The parser owns DWH/GraphDB data. Its .env values override inherited
    values from the main FastAPI process so a weekly job cannot accidentally
    write/read a legacy GraphDB instance.
    """
    env = dict(os.environ)

    parser_env_path = PARSER_ROOT / ".env"

    if parser_env_path.exists():
        from dotenv import dotenv_values

        for key, value in dotenv_values(parser_env_path).items():
            if key and value is not None:
                env[str(key)] = str(value)

    # V24.1: isolate parser DWH from FastAPI application DATABASE_URL.
    dwh_database_url = (
        env.get("DWH_DATABASE_URL")
        or "postgresql://hydro:hydro@localhost:5433/hydro_dwh"
    ).strip()

    # psycopg.connect() needs a PostgreSQL/libpq URI, not SQLAlchemy dialect syntax.
    dwh_database_url = (
        dwh_database_url
        .replace("postgresql+psycopg://", "postgresql://", 1)
        .replace("postgres+psycopg://", "postgresql://", 1)
    )

    env["DWH_DATABASE_URL"] = dwh_database_url
    env["DATABASE_URL"] = dwh_database_url

    graphdb_url = (
        env.get("GRAPHDB_URL")
        or "http://localhost:7201"
    ).rstrip("/")

    repository = (
        env.get("GRAPHDB_REPOSITORY")
        or "hydro-kg"
    ).strip()

    # Normalize all GraphDB aliases used by old/new parser modules.
    env["GRAPHDB_URL"] = graphdb_url
    env["GRAPHDB_REPOSITORY"] = repository
    env["GRAPHDB_REPOSITORY_URL"] = (
        f"{graphdb_url}/repositories/{repository}"
    )
    env["GRAPHDB_BASE_URL"] = graphdb_url
    env["GRAPHDB_REPO"] = repository

    # Keep the parser root first on PYTHONPATH.
    existing_pythonpath = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        str(PARSER_ROOT)
        + (os.pathsep + existing_pythonpath if existing_pythonpath else "")
    )

    return env


def _command(parser_mode: str) -> list[str]:
    cmd = [
        _parser_python(),
        "-m",
        "src.cli",
        "production-run",
    ]

    if parser_mode == "changed_only":
        cmd.append("--changed-only")

    return cmd



def run_ingestion_cycle(
    trigger_type: str = "scheduled",
    user_id: int | None = None,
) -> dict[str, Any]:
    schedule = get_schedule()

    parser_mode = str(
        schedule.get("parser_mode")
        or "changed_only"
    )

    cmd = _command(parser_mode)
    command_text = subprocess.list2cmdline(cmd)

    if not PARSER_ROOT.exists():
        raise RuntimeError(
            f"Parser root not found: {PARSER_ROOT}"
        )

    parser_env = _parser_env()

    engine = get_engine()

    with engine.connect() as lock_conn:
        locked = bool(
            lock_conn.execute(
                text(
                    "SELECT pg_try_advisory_lock(:id)"
                ),
                {"id": LOCK_ID},
            ).scalar_one()
        )

        if not locked:
            return {
                "status": "skipped",
                "reason": (
                    "another ingestion cycle "
                    "is already running"
                ),
            }

        run_id = create_run(
            trigger_type,
            command_text,
        )
        started_at = datetime.now(timezone.utc).isoformat()
        source_registry = _report_source_registry()
        sources = [str(row["source_id"]) for row in source_registry]
        before_counts = collect_counts()

        mark_schedule_started()

        try:
            timeout = int(
                os.getenv(
                    "PARSER_AUTOMATION_TIMEOUT_SECONDS",
                    "7200",
                )
            )

            completed = subprocess.run(
                cmd,
                cwd=PARSER_ROOT,
                env=parser_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )

            returncode = int(
                completed.returncode
            )

            code_meaning = {
                0: (
                    "pipeline OK + "
                    "acceptance OK"
                ),
                10: "pipeline failed",
                20: "acceptance failed",
                30: (
                    "pipeline + "
                    "acceptance failed"
                ),
            }.get(
                returncode,
                f"unexpected exit code {returncode}",
            )

            parser_meta = {
                "command": command_text,
                "python": _parser_python(),
                "parser_root": str(PARSER_ROOT),
                "parser_mode": parser_mode,
                "returncode": returncode,
                "returncode_meaning": code_meaning,
                "graphdb_url": parser_env.get(
                    "GRAPHDB_URL"
                ),
                "graphdb_repository": parser_env.get(
                    "GRAPHDB_REPOSITORY"
                ),
                "graphdb_repository_url": parser_env.get(
                    "GRAPHDB_REPOSITORY_URL"
                ),
                "stdout_tail": _tail(
                    completed.stdout
                ),
                "stderr_tail": _tail(
                    completed.stderr
                ),
            }

            if returncode != 0:
                mark_schedule_failed()
                ingestion_report = create_ingestion_report(
                    job_id=run_id, trigger_type=trigger_type, user_id=user_id,
                    returncode=returncode, before=before_counts,
                    after=collect_counts(), started_at=started_at, sources=sources,
                    source_registry=source_registry,
                )

                finish_run(
                    run_id,
                    status="failed",
                    returncode=returncode,
                    report_id=ingestion_report["id"],
                    stdout_tail=parser_meta[
                        "stdout_tail"
                    ],
                    stderr_tail=parser_meta[
                        "stderr_tail"
                    ],
                    metrics={
                        "parser_mode": parser_mode,
                        "returncode_meaning": (
                            code_meaning
                        ),
                        "parser_python": (
                            _parser_python()
                        ),
                        "graphdb_url": (
                            parser_env.get(
                                "GRAPHDB_URL"
                            )
                        ),
                        "graphdb_repository_url": (
                            parser_env.get(
                                "GRAPHDB_REPOSITORY_URL"
                            )
                        ),
                    },
                    error=(
                        "production-run failed: "
                        f"{code_meaning} "
                        f"(code {returncode})"
                    ),
                )

                return {
                    "status": "failed",
                    "run_id": run_id,
                    "report_id": ingestion_report["id"],
                    **parser_meta,
                }

            after_counts = collect_counts()
            snapshot = publish_snapshot(run_id, before_counts, after_counts)
            ingestion_report = create_ingestion_report(
                job_id=run_id, trigger_type=trigger_type, user_id=user_id,
                returncode=0, before=before_counts, after=after_counts,
                snapshot_id=snapshot["snapshot_id"],
                started_at=started_at, sources=sources, source_registry=source_registry,
            )
            # Digest is created ONLY after a real parser success (exit 0).
            report = create_data_digest_report(
                trigger_type=trigger_type,
                user_id=user_id,
                parser_run=parser_meta,
            )

            mark_schedule_success()

            finish_run(
                run_id,
                status="completed",
                returncode=0,
                stdout_tail=parser_meta[
                    "stdout_tail"
                ],
                stderr_tail=parser_meta[
                    "stderr_tail"
                ],
                report_id=ingestion_report["id"],
                metrics={
                    "parser_mode": parser_mode,
                    "returncode_meaning": (
                        code_meaning
                    ),
                    "parser_python": (
                        _parser_python()
                    ),
                    "graphdb_url": (
                        parser_env.get(
                            "GRAPHDB_URL"
                        )
                    ),
                    "graphdb_repository_url": (
                        parser_env.get(
                            "GRAPHDB_REPOSITORY_URL"
                        )
                    ),
                    "data_digest_report_id": (
                        report["id"]
                    ),
                },
            )

            return {
                "status": "completed",
                "run_id": run_id,
                "report_id": report["id"],
                "ingestion_report_id": ingestion_report["id"],
                "snapshot_id": snapshot["snapshot_id"],
                **parser_meta,
            }

        except subprocess.TimeoutExpired as exc:
            mark_schedule_failed()
            ingestion_report = create_ingestion_report(
                job_id=run_id, trigger_type=trigger_type, user_id=user_id,
                returncode=124, before=before_counts, after=collect_counts(),
                started_at=started_at, sources=sources, source_registry=source_registry,
            )

            stdout = (
                exc.stdout.decode(
                    "utf-8",
                    errors="replace",
                )
                if isinstance(
                    exc.stdout,
                    bytes,
                )
                else exc.stdout
            )

            stderr = (
                exc.stderr.decode(
                    "utf-8",
                    errors="replace",
                )
                if isinstance(
                    exc.stderr,
                    bytes,
                )
                else exc.stderr
            )

            finish_run(
                run_id,
                status="failed",
                error=(
                    f"Parser timeout after "
                    f"{timeout}s"
                ),
                report_id=ingestion_report["id"],
                stdout_tail=_tail(stdout),
                stderr_tail=_tail(stderr),
                metrics={
                    "parser_mode": parser_mode,
                    "parser_python": (
                        _parser_python()
                    ),
                    "graphdb_url": (
                        parser_env.get(
                            "GRAPHDB_URL"
                        )
                    ),
                },
            )

            return {
                "status": "failed",
                "run_id": run_id,
                "report_id": ingestion_report["id"],
                "error": (
                    f"Parser timeout after "
                    f"{timeout}s"
                ),
            }

        except Exception as exc:
            mark_schedule_failed()
            ingestion_report = create_ingestion_report(
                job_id=run_id, trigger_type=trigger_type, user_id=user_id,
                returncode=1, before=before_counts, after=collect_counts(),
                started_at=started_at, sources=sources, source_registry=source_registry,
            )

            finish_run(
                run_id,
                status="failed",
                error=type(exc).__name__,
                report_id=ingestion_report["id"],
                metrics={
                    "parser_mode": parser_mode,
                    "parser_python": (
                        _parser_python()
                    ),
                    "graphdb_url": (
                        parser_env.get(
                            "GRAPHDB_URL"
                        )
                    ),
                },
            )

            return {
                "status": "failed",
                "run_id": run_id,
                "report_id": ingestion_report["id"],
                "error": type(exc).__name__,
            }

        finally:
            try:
                lock_conn.execute(
                    text(
                        "SELECT pg_advisory_unlock(:id)"
                    ),
                    {"id": LOCK_ID},
                )
            except Exception:
                pass
