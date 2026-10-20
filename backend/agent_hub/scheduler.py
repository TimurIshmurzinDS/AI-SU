from __future__ import annotations

from datetime import datetime, timedelta
import os
from pathlib import Path
import subprocess
import sys
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from .db import ensure_schema, get_schedule, set_next_run
from .runner import run_ingestion_cycle


JOB_ID = "ai-energy-weekly-ingestion"
FORECAST_JOB_ID = "ai-su-forecast-sync"
_scheduler: BackgroundScheduler | None = None


def _parse_time(value) -> tuple[int, int]:
    if hasattr(value, "hour"):
        return int(value.hour), int(value.minute)
    text = str(value or "03:00")
    parts = text.split(":")
    return int(parts[0]), int(parts[1])


def validate_schedule(config: dict) -> None:
    frequency = str(config.get("frequency") or "weekly")
    if frequency not in {
        "daily",
        "every_n_days",
        "weekly",
        "biweekly",
        "monthly",
    }:
        raise ValueError(f"Unsupported frequency: {frequency}")

    interval = int(config.get("interval_value") or 1)
    if not 1 <= interval <= 365:
        raise ValueError("interval_value must be between 1 and 365")

    weekday = int(config.get("weekday") or 0)
    if not 0 <= weekday <= 6:
        raise ValueError("weekday must be between 0 and 6")

    _parse_time(config.get("run_time"))

    timezone = str(config.get("timezone") or "Asia/Almaty")
    ZoneInfo(timezone)

    if str(config.get("parser_mode") or "changed_only") not in {
        "changed_only",
        "full",
    }:
        raise ValueError("parser_mode must be changed_only or full")


def build_trigger(config: dict):
    validate_schedule(config)
    timezone = ZoneInfo(str(config.get("timezone") or "Asia/Almaty"))
    hour, minute = _parse_time(config.get("run_time"))
    frequency = str(config.get("frequency") or "weekly")
    interval = int(config.get("interval_value") or 1)
    weekday = int(config.get("weekday") or 0)

    if frequency == "daily":
        return CronTrigger(
            hour=hour,
            minute=minute,
            timezone=timezone,
        )

    if frequency == "weekly":
        return CronTrigger(
            day_of_week=weekday,
            hour=hour,
            minute=minute,
            timezone=timezone,
        )

    if frequency == "monthly":
        return CronTrigger(
            day=1,
            hour=hour,
            minute=minute,
            timezone=timezone,
        )

    days = 14 if frequency == "biweekly" else interval
    now = datetime.now(timezone)
    start = now.replace(
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )
    if start <= now:
        start += timedelta(days=days)

    return IntervalTrigger(
        days=days,
        start_date=start,
        timezone=timezone,
    )


def _persist_next() -> None:
    if _scheduler is None:
        return
    job = _scheduler.get_job(JOB_ID)
    set_next_run(job.next_run_time if job else None)


def _run_forecast_sync() -> None:
    project_root = Path(__file__).resolve().parents[2]
    parser_root = project_root / "AI-For-Energy-parser"
    models = [
        value.strip()
        for value in os.getenv("FORECAST_SYNC_MODELS", "gfs,ifs,aifs,icon").split(",")
        if value.strip()
    ]
    for model in models:
        subprocess.run(
            [sys.executable, "-m", "src.cli", "forecast-sync", "--model", model, "--apply"],
            cwd=parser_root,
            check=True,
            timeout=int(os.getenv("FORECAST_SYNC_TIMEOUT_SECONDS", "3600")),
        )


def configure_forecast_scheduler(scheduler) -> bool:
    existing = scheduler.get_job(FORECAST_JOB_ID)
    if existing:
        scheduler.remove_job(FORECAST_JOB_ID)
    enabled = os.getenv("FORECAST_SYNC_ENABLED", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    if not enabled:
        return False
    interval_hours = max(1, min(int(os.getenv("FORECAST_SYNC_INTERVAL_HOURS", "6")), 24))
    scheduler.add_job(
        _run_forecast_sync,
        trigger=IntervalTrigger(hours=interval_hours),
        id=FORECAST_JOB_ID,
        replace_existing=True,
        max_instances=1,
        coalesce=True,
        misfire_grace_time=1800,
    )
    return True


def reschedule_agent_scheduler() -> dict:
    global _scheduler
    ensure_schema()
    config = get_schedule()
    validate_schedule(config)

    if _scheduler is None:
        _scheduler = BackgroundScheduler(
            timezone=ZoneInfo(
                str(config.get("timezone") or "Asia/Almaty")
            )
        )

    if not _scheduler.running:
        _scheduler.start()

    old = _scheduler.get_job(JOB_ID)
    if old:
        _scheduler.remove_job(JOB_ID)

    if config.get("enabled"):
        _scheduler.add_job(
            run_ingestion_cycle,
            trigger=build_trigger(config),
            id=JOB_ID,
            replace_existing=True,
            kwargs={"trigger_type": "scheduled"},
            max_instances=1,
            coalesce=True,
            misfire_grace_time=3600,
        )

    configure_forecast_scheduler(_scheduler)

    _persist_next()
    return schedule_with_runtime()


def start_agent_scheduler() -> None:
    reschedule_agent_scheduler()


def stop_agent_scheduler() -> None:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
    _scheduler = None


def schedule_with_runtime() -> dict:
    config = get_schedule()
    if _scheduler is not None:
        job = _scheduler.get_job(JOB_ID)
        config["next_run_at"] = job.next_run_time if job else None
    return config
