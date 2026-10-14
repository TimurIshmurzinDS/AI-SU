"""Idempotent EO publication across the file catalog, DWH and GraphDB.

Raster processing is intentionally separated from cross-store publication.  A
completed processing run remains the durable retry source even when PostgreSQL
or GraphDB is temporarily unavailable.
"""
from __future__ import annotations

from typing import Any, Callable

from .catalog import EOCatalog, catalog, utc_now


def _failed(reason: str, exc: Exception) -> dict[str, Any]:
    return {"state": "PARTIAL", "reason": reason, "safe_detail": type(exc).__name__}


def publish_outputs(
    scene: dict[str, Any],
    run: dict[str, Any],
    rows: list[dict[str, Any]],
    *,
    runtime_catalog: EOCatalog = catalog,
    dwh_publisher: Callable[[dict[str, Any], dict[str, Any], list[dict[str, Any]]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Publish one immutable processing result and persist its store states."""

    try:
        if dwh_publisher is None:
            from .dwh import publish as dwh_publisher

        dwh = dwh_publisher(scene, run, rows)
    except Exception as exc:  # durable catalog allows a later replay
        dwh = _failed("DWH_PUBLICATION_FAILED", exc)

    try:
        from .graph import publish_provenance

        graph = publish_provenance(scene, run, rows)
    except Exception as exc:  # durable catalog allows a later replay
        graph = _failed("GRAPH_PUBLICATION_FAILED", exc)

    state = "PUBLISHED" if dwh.get("state") == "PUBLISHED" and graph.get("state") == "PUBLISHED" else "PARTIAL"
    publication = {
        "state": state,
        "dwh": dwh,
        "graph": graph,
        "attempted_at": utc_now(),
        "observation_count": len(rows),
    }
    persisted_run = {**run, "publication": publication}
    runtime_catalog.save_run(persisted_run)
    return {"run": persisted_run, "publication": publication}


def reconcile_catalog(*, runtime_catalog: EOCatalog = catalog) -> dict[str, Any]:
    """Replay every completed run into DWH/KG without rerunning raster work."""

    results: list[dict[str, Any]] = []
    for run in sorted(runtime_catalog.list("runs", limit=500), key=lambda item: item.get("processing_run_id", "")):
        if run.get("status") not in {"COMPLETED", "SUPERSEDED"}:
            continue
        scene = runtime_catalog.get("scenes", str(run.get("scene_id") or ""))
        if scene is None:
            results.append({
                "processing_run_id": run.get("processing_run_id"),
                "state": "BLOCKED",
                "reason": "SCENE_NOT_IN_CATALOG",
            })
            continue
        rows, _ = runtime_catalog.observations(
            entity_id=run.get("canonical_entity_id"), include_history=True, limit=500,
        )
        selected = [row for row in rows if row.get("processing_run_id") == run.get("processing_run_id")]
        if not selected:
            results.append({
                "processing_run_id": run.get("processing_run_id"),
                "state": "BLOCKED",
                "reason": "OBSERVATIONS_NOT_IN_CATALOG",
            })
            continue
        publication = publish_outputs(scene, run, selected, runtime_catalog=runtime_catalog)
        results.append({
            "processing_run_id": run.get("processing_run_id"),
            "state": publication["publication"]["state"],
            "observations": len(selected),
            "dwh": publication["publication"]["dwh"].get("state"),
            "graph": publication["publication"]["graph"].get("state"),
        })
    return {
        "state": "PUBLISHED" if results and all(item["state"] == "PUBLISHED" for item in results) else "PARTIAL",
        "runs": results,
        "published": sum(item["state"] == "PUBLISHED" for item in results),
        "blocked": sum(item["state"] == "BLOCKED" for item in results),
        "partial": sum(item["state"] == "PARTIAL" for item in results),
    }
