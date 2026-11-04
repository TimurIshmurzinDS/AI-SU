"""Dry-run-first orchestration for bounded official forecast synchronization."""

from __future__ import annotations

import hashlib
import json
import os
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import typer

from src.dwh.forecast import publish_forecast_artifact, upsert_forecast_manifest
from src.forecast.adapters import EcmwfOpenDataAdapter, GfsAdapter, IconAdapter
from src.forecast.models import ForecastArtifact, ForecastAsset, ForecastRunManifest
from src.forecast.processing import KAZAKHSTAN_BBOX, open_normalized_grid
from src.forecast.products import (
    build_cyclone_candidates,
    build_scalar_product,
    build_wind_product,
)


DEFAULT_QUOTA_BYTES = 20 * 1024 * 1024 * 1024


def _adapter_for(model_id: str):
    if model_id == "gfs":
        return GfsAdapter()
    if model_id in {"ifs", "aifs"}:
        return EcmwfOpenDataAdapter(model_id=model_id)
    if model_id == "icon":
        return IconAdapter()
    raise ValueError(f"unknown forecast model: {model_id}")


def _store_root() -> Path:
    return Path(os.getenv("FORECAST_STORE_ROOT", "storage/forecast")).resolve()


def _quota_bytes() -> int:
    try:
        value = int(os.getenv("FORECAST_STORAGE_QUOTA_BYTES", str(DEFAULT_QUOTA_BYTES)))
    except ValueError as exc:
        raise ValueError("FORECAST_STORAGE_QUOTA_BYTES must be an integer") from exc
    if value < 1:
        raise ValueError("FORECAST_STORAGE_QUOTA_BYTES must be positive")
    return value


def _store_size(root: Path) -> int:
    return sum(path.stat().st_size for path in root.rglob("*") if path.is_file()) if root.exists() else 0


def _raw_path(root: Path, asset: ForecastAsset) -> Path:
    """Deduplicate provider files while preserving per-field artifact identity."""

    source_key = hashlib.sha256(asset.source_url.encode("utf-8")).hexdigest()[:32]
    return root / "raw" / asset.model_id / asset.run_id / f"{asset.lead_hour:03d}-{source_key}.grib2"


@contextmanager
def _run_lock(root: Path, run_id: str):
    lock = root / ".locks" / f"{run_id}.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        raise RuntimeError(f"forecast synchronization for {run_id} is already running") from exc
    try:
        os.write(descriptor, f"pid={os.getpid()}\n".encode("ascii"))
        os.close(descriptor)
        yield
    finally:
        lock.unlink(missing_ok=True)


def _select_run(
    runs: list[ForecastRunManifest], run_time: datetime | None
) -> tuple[ForecastRunManifest, list[str]]:
    if not runs:
        raise RuntimeError("no forecast runs were discovered")
    ordered = sorted(runs, key=lambda item: item.run_time, reverse=True)
    if run_time is not None:
        requested = run_time.astimezone(UTC)
        for run in ordered:
            if run.run_time.astimezone(UTC) == requested:
                return run, []
        raise ValueError(f"requested forecast run is unavailable: {requested.isoformat()}")
    complete = next((run for run in ordered if run.status == "complete"), None)
    selected = complete or ordered[0]
    newer_partial = [
        run.run_id
        for run in ordered
        if run.run_time > selected.run_time and run.status != "complete"
    ]
    return selected, newer_partial


def _process_asset(
    asset: ForecastAsset,
    raw: Path,
    output_root: Path,
) -> ForecastArtifact:
    """Build a product from the exact provider file acquired for ``asset``.

    Provider files are deduplicated by source URL because IFS/AIFS publish
    several fields in one GRIB. Reconstructing an asset-id filename here used
    to point at a file that had never been downloaded.
    """

    dataset = open_normalized_grid(raw, asset)
    product_root = output_root / "products"
    if asset.variable_id.startswith("wind"):
        u_name = next((name for name in ("u10", "u", "10u") if name in dataset), None)
        v_name = next((name for name in ("v10", "v", "10v") if name in dataset), None)
        if not u_name or not v_name:
            raise ValueError("wind asset does not contain both U and V components")
        return build_wind_product(dataset, u_name, v_name, asset.valid_time, product_root)
    if asset.variable_id == "cyclone_candidates":
        return build_cyclone_candidates(dataset, asset.valid_time, product_root)
    source_name = asset.variable_id
    if source_name not in dataset:
        if len(dataset.data_vars) != 1:
            raise ValueError(f"cannot resolve source field for {asset.variable_id}")
        source_name = next(iter(dataset.data_vars))
        dataset = dataset.rename({source_name: asset.variable_id})
        source_name = asset.variable_id
    return build_scalar_product(dataset, source_name, asset.valid_time, product_root)


def sync_forecast_run(
    model_id: str,
    run_time: datetime | None = None,
    variables: tuple[str, ...] | None = None,
    *,
    max_lead_hour: int | None = None,
    apply: bool = False,
) -> dict[str, Any]:
    """Discover one bounded run and optionally acquire/process/publish it."""

    adapter = _adapter_for(model_id)
    runs = adapter.discover_runs(datetime.now(UTC))
    selected, newer_partial = _select_run(runs, run_time)
    selected_variables = tuple(variables or selected.variable_ids)
    unknown = sorted(set(selected_variables) - set(selected.variable_ids))
    if unknown:
        raise ValueError(f"variables unavailable in {selected.run_id}: {', '.join(unknown)}")
    if max_lead_hour is not None and max_lead_hour < 0:
        raise ValueError("max_lead_hour cannot be negative")
    discovered_assets = adapter.discover_assets(selected, selected_variables, KAZAKHSTAN_BBOX)
    assets = [
        asset for asset in discovered_assets
        if max_lead_hour is None or asset.lead_hour <= max_lead_hour
    ]
    if not assets:
        raise RuntimeError("forecast lead limit selected no provider assets")
    bounded_leads = tuple(sorted({asset.lead_hour for asset in assets}))
    bounded_manifest = replace(
        selected,
        lead_hours=bounded_leads,
        variable_ids=selected_variables,
        available_from=selected.run_time + timedelta(hours=bounded_leads[0]),
        available_to=selected.run_time + timedelta(hours=bounded_leads[-1]),
        gaps=tuple(gap for gap in selected.gaps if gap <= bounded_leads[-1]),
        metadata=tuple(selected.metadata) + (
            ("sync_max_lead_hour", max_lead_hour),
            ("provider_lead_hours", tuple(selected.lead_hours)),
        ),
    )
    result: dict[str, Any] = {
        "mode": "APPLY" if apply else "DRY_RUN",
        "model_id": model_id,
        "run_id": selected.run_id,
        "run_status": selected.status,
        "lead_hours": list(bounded_leads),
        "provider_lead_hours": list(selected.lead_hours),
        "max_lead_hour": max_lead_hour,
        "variables": list(selected_variables),
        "asset_count": len(assets),
        "newer_partial_run_ids": newer_partial,
        "downloaded": 0,
        "reused": 0,
        "published_artifacts": 0,
        "blockers": (["PROVIDER_RUN_PARTIAL"] if selected.status != "complete" else []),
    }
    if not apply:
        return result

    root = _store_root()
    with _run_lock(root, selected.run_id):
        upsert_forecast_manifest(bounded_manifest)
        for asset in assets:
            raw = _raw_path(root, asset)
            sidecar = raw.with_name(f"{raw.name}.sha256")
            partial = raw.with_name(f"{raw.name}.part")
            partial.unlink(missing_ok=True)
            downloaded_now = False
            if raw.is_file() and sidecar.is_file():
                result["reused"] += 1
            else:
                adapter.acquire(asset, raw)
                result["downloaded"] += 1
                downloaded_now = True
            if _store_size(root) > _quota_bytes():
                if downloaded_now:
                    raw.unlink(missing_ok=True)
                    sidecar.unlink(missing_ok=True)
                raise RuntimeError("forecast storage quota exceeded")
            artifact = _process_asset(asset, raw, root)
            publish_forecast_artifact(artifact)
            result["published_artifacts"] += 1
    return result


def discover_forecasts(model_id: str) -> dict[str, Any]:
    adapter = _adapter_for(model_id)
    runs = adapter.discover_runs(datetime.now(UTC))
    return {
        "model_id": model_id,
        "runs": [
            {
                "run_id": run.run_id,
                "run_time": run.run_time.isoformat(),
                "status": run.status,
                "lead_hours": list(run.lead_hours),
                "gaps": list(run.gaps),
                "variables": list(run.variable_ids),
            }
            for run in runs
        ],
    }


def audit_forecast_store() -> dict[str, Any]:
    root = _store_root()
    files = sorted(path for path in root.rglob("*") if path.is_file()) if root.exists() else []
    partials = [path for path in files if path.suffix == ".part"]
    digest = hashlib.sha256(
        "\n".join(str(path.relative_to(root)).replace("\\", "/") for path in files).encode("utf-8")
    ).hexdigest()
    return {
        "store_root": str(root),
        "file_count": len(files),
        "size_bytes": sum(path.stat().st_size for path in files),
        "interrupted_downloads": [str(path.relative_to(root)) for path in partials],
        "inventory_checksum": digest,
        "quota_bytes": _quota_bytes(),
    }


def register_forecast_commands(app: typer.Typer) -> None:
    @app.command("forecast-discover")
    def forecast_discover(model: str = typer.Option(..., "--model")):
        typer.echo(json.dumps(discover_forecasts(model), ensure_ascii=False, indent=2))

    @app.command("forecast-sync")
    def forecast_sync(
        model: str = typer.Option(..., "--model"),
        variable: list[str] = typer.Option([], "--variable"),
        run: str | None = typer.Option(None, "--run"),
        max_lead_hour: int | None = typer.Option(None, "--max-lead-hour", min=0),
        apply: bool = typer.Option(False, "--apply"),
    ):
        run_time = datetime.fromisoformat(run.replace("Z", "+00:00")) if run else None
        typer.echo(json.dumps(sync_forecast_run(
            model,
            run_time=run_time,
            variables=tuple(variable) or None,
            max_lead_hour=max_lead_hour,
            apply=apply,
        ), ensure_ascii=False, indent=2))

    @app.command("forecast-audit")
    def forecast_audit():
        typer.echo(json.dumps(audit_forecast_store(), ensure_ascii=False, indent=2))

    @app.command("forecast-sync-all")
    def forecast_sync_all(
        model: list[str] = typer.Option([], "--model"),
        profile: str = typer.Option("operational", "--profile"),
        apply: bool = typer.Option(False, "--apply"),
    ):
        from dataclasses import asdict

        from src.orchestration.forecast_sync import run_forecast_sync_plan

        result = run_forecast_sync_plan(
            tuple(model) or ("gfs", "ifs", "aifs", "icon"),
            profile,
            apply=apply,
        )
        typer.echo(json.dumps(asdict(result), ensure_ascii=False, indent=2, default=str))
        if result.failed:
            raise typer.Exit(code=1)
