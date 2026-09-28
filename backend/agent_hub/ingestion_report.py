"""Deterministic, evidence-based report for a parser execution."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from backend.data_snapshot import _deltas
from .db import insert_report


def create_ingestion_report(*, job_id: int, trigger_type: str, user_id: int | None,
                            returncode: int, before: dict[str, Any],
                            after: dict[str, Any] | None,
                            snapshot_id: str | None = None,
                            started_at: str | None = None,
                            sources: list[str] | None = None,
                            source_registry: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    after = after or before
    deltas = _deltas(before, after)
    measured = [value for value in deltas.values() if value is not None]
    changed = any(value != 0 for value in measured)
    stages = {
        "RAW": "WORKING" if (after.get("raw_assets") or 0) > (before.get("raw_assets") or 0) else "PARTIAL",
        "BRONZE": "PARTIAL", "NORMALIZATION": "PARTIAL", "CANONICALIZATION": "PARTIAL",
        "DWH": "WORKING" if any(value != 0 for key, value in deltas.items() if key.startswith("dwh.") and value is not None) else "PARTIAL",
        "GRAPHDB": "WORKING" if any(value != 0 for key, value in deltas.items() if key.startswith("graph_") and value is not None) else "PARTIAL",
        "GIS": "WORKING" if deltas.get("gis_features") not in (None, 0) else "PARTIAL",
        "EO CATALOG": "WORKING" if deltas.get("eo_scenes") not in (None, 0) else "PARTIAL",
        "APPLICATION SNAPSHOT": "WORKING" if snapshot_id else "NOT_TRIGGERED",
        "FRONTEND": "NOT_TRIGGERED",
    }
    if returncode:
        stages = {key: "FAILED" if key == "APPLICATION SNAPSHOT" else value for key, value in stages.items()}
    warnings = []
    if returncode == 0 and not changed:
        warnings.append("Parser exited successfully, but no measured store counter changed. This can be a deduplicated run or an unpublished projection.")
    if any(value is None for value in deltas.values()):
        warnings.append("One or more stores could not be counted; their changes remain unverified.")
    finished_at = datetime.now(timezone.utc).isoformat()
    registry_rows = source_registry or []
    actual_sources = sources or [str(row.get("source_id")) for row in registry_rows if row.get("source_id")]
    source_summary = ", ".join(
        f"{row.get('source_id')} [{row.get('status') or 'UNVERIFIED'}]"
        for row in registry_rows if row.get("source_id")
    ) or ", ".join(actual_sources) or "unverified"
    lines = [f"# Ingestion job {job_id}", "", f"Sources: {source_summary}",
             f"Started: {started_at or 'unknown'}", f"Finished: {finished_at}",
             f"Parser return code: {returncode}",
             f"Snapshot: {snapshot_id or 'not published'}", "", "## Stage audit", ""]
    lines.extend(f"- {key}: {value}" for key, value in stages.items())
    lines += ["", "## Measured deltas", ""]
    lines.extend(f"- {key}: {value if value is not None else 'unverified'}" for key, value in deltas.items())
    if warnings:
        lines += ["", "## Warnings", ""] + [f"- {item}" for item in warnings]
    return insert_report(
        report_type="ingestion", title=f"Ingestion job {job_id}",
        summary=("Measured data changed" if changed else "No measured data change")
                if returncode == 0 else f"Parser failed with code {returncode}",
        content_markdown="\n".join(lines),
        content_json={"job_id": job_id, "sources": actual_sources,
                      "source_registry": registry_rows,
                      "started_at": started_at, "finished_at": finished_at,
                      "before": before, "after": after,
                      "deltas": deltas, "stages": stages, "warnings": warnings,
                      "snapshot_id": snapshot_id, "returncode": returncode},
        agent_name="Ingestion Orchestrator", provider="deterministic", model=None,
        trigger_type=trigger_type, status="completed" if returncode == 0 else "failed",
        source_refs=[{"type": "source", "source_id": source} for source in actual_sources],
        metrics={"deltas": deltas, "snapshot_id": snapshot_id},
        created_by_user_id=user_id,
    )
