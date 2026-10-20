"""Bounded, model-aware orchestration for official GFS and AIFS products."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Callable


SUPPORTED_MODELS = ("gfs", "aifs")

_PROFILES = {
    "quick": {
        "gfs": (72, ("wind_10m", "precipitation_accumulation", "air_temperature_2m")),
        "aifs": (72, ("wind_10m", "precipitation_accumulation", "air_temperature_2m")),
    },
    "operational": {
        "gfs": (168, (
            "wind_10m", "precipitation_rate", "precipitation_accumulation",
            "air_temperature_2m", "cloud_total", "mean_sea_level_pressure",
            "relative_humidity", "snow_depth", "cape",
        )),
        "aifs": (240, (
            "wind_10m", "precipitation_accumulation", "air_temperature_2m",
            "cloud_total", "mean_sea_level_pressure", "relative_humidity",
            "snow_depth", "cape",
        )),
    },
    "extended": {
        "gfs": (384, (
            "wind_10m", "precipitation_rate", "precipitation_accumulation",
            "air_temperature_2m", "cloud_total", "mean_sea_level_pressure",
            "relative_humidity", "snow_depth", "cape",
        )),
        "aifs": (360, (
            "wind_10m", "precipitation_accumulation", "air_temperature_2m",
            "cloud_total", "mean_sea_level_pressure", "relative_humidity",
            "snow_depth", "cape",
        )),
    },
}


@dataclass
class ForecastSyncStage:
    name: str
    model_id: str
    variables: tuple[str, ...]
    max_lead_hour: int
    command: list[str]
    status: str = "PENDING"
    return_code: int | None = None
    duration_seconds: float = 0.0
    error: str | None = None


@dataclass
class ForecastSyncResult:
    profile: str
    models: list[str]
    apply: bool
    started_at: str
    stages: list[ForecastSyncStage] = field(default_factory=list)
    success: int = 0
    failed: int = 0
    report_path: str | None = None


def build_forecast_sync_plan(
    models: tuple[str, ...] = SUPPORTED_MODELS,
    profile: str = "operational",
    *,
    apply: bool = False,
    python_executable: str | None = None,
) -> list[ForecastSyncStage]:
    if profile not in _PROFILES:
        raise ValueError(f"unknown forecast synchronization profile: {profile}")
    unknown = [model for model in models if model not in SUPPORTED_MODELS]
    if unknown:
        raise ValueError(f"unsupported scheduled model: {', '.join(unknown)}")
    if len(models) != len(set(models)):
        raise ValueError("scheduled model IDs must be unique")

    py = python_executable or sys.executable
    stages: list[ForecastSyncStage] = []
    for model_id in models:
        max_lead_hour, variables = _PROFILES[profile][model_id]
        command = [
            py, "-m", "src.cli", "forecast-sync",
            "--model", model_id,
            "--max-lead-hour", str(max_lead_hour),
        ]
        for variable in variables:
            command.extend(("--variable", variable))
        if apply:
            command.append("--apply")
        stages.append(ForecastSyncStage(
            name=f"sync-{model_id}-{profile}",
            model_id=model_id,
            variables=variables,
            max_lead_hour=max_lead_hour,
            command=command,
        ))
    return stages


def _execute(stage: ForecastSyncStage) -> ForecastSyncStage:
    started = time.perf_counter()
    try:
        completed = subprocess.run(stage.command, check=False)
        stage.return_code = completed.returncode
        stage.status = "SUCCESS" if completed.returncode == 0 else "FAILED"
        if completed.returncode:
            stage.error = f"exit_code={completed.returncode}"
    except Exception as exc:
        stage.return_code = 1
        stage.status = "FAILED"
        stage.error = f"{type(exc).__name__}: {exc}"
    finally:
        stage.duration_seconds = round(time.perf_counter() - started, 3)
    return stage


def _default_report_path() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return Path("storage/orchestration/forecast_sync") / f"forecast_sync_{stamp}.json"


def run_forecast_sync_plan(
    models: tuple[str, ...] = SUPPORTED_MODELS,
    profile: str = "operational",
    *,
    apply: bool = False,
    executor: Callable[[ForecastSyncStage], ForecastSyncStage] | None = None,
    report_path: str | Path | None = None,
) -> ForecastSyncResult:
    result = ForecastSyncResult(
        profile=profile,
        models=list(models),
        apply=apply,
        started_at=datetime.now(UTC).isoformat(),
    )
    runner = executor or _execute
    for stage in build_forecast_sync_plan(models, profile, apply=apply):
        # Provider failures are isolated: a delayed GFS cycle must not suppress
        # an available AIFS cycle, and vice versa.
        result.stages.append(runner(stage))
    result.success = sum(stage.status == "SUCCESS" for stage in result.stages)
    result.failed = sum(stage.status == "FAILED" for stage in result.stages)

    path = Path(report_path) if report_path else _default_report_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    result.report_path = str(path)
    payload = asdict(result)
    rendered = json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
    path.write_text(rendered, encoding="utf-8")
    latest = path.parent / "latest.json"
    latest.write_text(rendered, encoding="utf-8")
    return result


def _positive_int(value: str) -> int:
    parsed = int(value)
    if parsed < 1:
        raise argparse.ArgumentTypeError("must be positive")
    return parsed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", action="append", choices=SUPPORTED_MODELS)
    parser.add_argument("--profile", choices=tuple(_PROFILES), default=os.getenv("FORECAST_SYNC_PROFILE", "operational"))
    parser.add_argument("--apply", action="store_true", help="Acquire/process/publish; omitted means dry-run discovery only.")
    parser.add_argument("--loop", action="store_true", help="Repeat after the configured interval.")
    parser.add_argument(
        "--interval-seconds",
        type=_positive_int,
        default=int(os.getenv("FORECAST_SYNC_INTERVAL_SECONDS", "10800")),
    )
    args = parser.parse_args()
    models = tuple(args.model or SUPPORTED_MODELS)

    while True:
        result = run_forecast_sync_plan(models, args.profile, apply=args.apply)
        print(json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str))
        if not args.loop:
            return 1 if result.failed else 0
        try:
            time.sleep(args.interval_seconds)
        except KeyboardInterrupt:
            return 130


if __name__ == "__main__":
    raise SystemExit(main())
