"""Published application data version and observable cross-store counters."""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend.agent_hub.profiler import PARSER_ROOT, dwh_snapshot, graph_snapshot

SNAPSHOT_PATH = Path(__file__).resolve().parent / "data" / "processed" / "application_snapshot.json"


def _manifest_count() -> int:
    root = PARSER_ROOT / "storage" / "bronze" / "manifests"
    return sum(1 for _ in root.rglob("*.json")) if root.exists() else 0


def _eo_count() -> int:
    try:
        from backend.eo.catalog import catalog
        return len(catalog.list("scenes", limit=500))
    except (OSError, ValueError, TypeError, ImportError):
        path = PARSER_ROOT / "storage" / "bronze" / "eo_scenes" / "catalog.json"
        try:
            return len(json.loads(path.read_text(encoding="utf-8")).get("scenes", {}))
        except (OSError, ValueError, TypeError):
            return 0


def _normalized_count() -> int:
    total = 0
    for name in ("public_hydro_facts", "data_egov_water"):
        root = PARSER_ROOT / "storage" / "bronze" / "normalized" / name
        for path in root.glob("*.json") if root.exists() else []:
            try:
                total += int(json.loads(path.read_text(encoding="utf-8")).get("record_count") or 0)
            except (OSError, ValueError, TypeError):
                continue
    return total


def collect_counts(*, include_map: bool = True) -> dict[str, Any]:
    dwh = dwh_snapshot()
    graph = graph_snapshot()
    view_names = list(dwh.get("view_names") or [])
    view_counts = dict(dwh.get("view_counts") or {})
    hpp_hydrology_views = {
        name: view_counts.get(name)
        for name in view_names
        if name.startswith("vw_hpp_hydrology_")
    }
    result: dict[str, Any] = {
        "dwh": {"status": dwh.get("status"), "tables": dwh.get("tables"),
                "views": dwh.get("views"),
                "table_names": list(dwh.get("table_names") or []),
                "view_names": view_names,
                "counts": dwh.get("counts", {}),
                "view_counts": view_counts,
                "hpp_hydrology_analytical_views": hpp_hydrology_views},
        "graphdb": {
            key: graph.get(key)
            for key in (
                "status",
                "semantic_triples",
                "provenance_triples",
                "application_knowledge_triples",
                "knowledge_triples_total",
                "hydro_reference_triples",
                "named_graph_counts",
                "total_named_graph_triples",
            )
        },
        "raw_assets": _manifest_count(),
        "bronze": {"normalized_records": _normalized_count()},
        "eo_catalog": {"scenes": _eo_count()},
    }
    if include_map:
        try:
            from backend.analytics.map_service import map_features
            mapped = map_features(limit=7000)
            result["gis"] = {"status": "ok", "features": len(mapped.get("features", [])),
                             "counts": mapped.get("categories", {}),
                             "canonical_entity_ids": sorted({
                                 str(item["canonical_entity_id"])
                                 for item in mapped.get("features", [])
                                 if item.get("canonical_entity_id")
                             })}
        except Exception:
            result["gis"] = {"status": "error", "features": None}
    return result


def _deltas(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    keys = {
        "raw_assets": (before.get("raw_assets"), after.get("raw_assets")),
        "normalized_records": ((before.get("bronze") or {}).get("normalized_records", 0),
                               (after.get("bronze") or {}).get("normalized_records", 0)),
        "eo_scenes": ((before.get("eo_catalog") or {}).get("scenes"), (after.get("eo_catalog") or {}).get("scenes")),
        "graph_semantic_triples": ((before.get("graphdb") or {}).get("semantic_triples"), (after.get("graphdb") or {}).get("semantic_triples")),
        "graph_provenance_triples": ((before.get("graphdb") or {}).get("provenance_triples"), (after.get("graphdb") or {}).get("provenance_triples")),
        "gis_features": ((before.get("gis") or {}).get("features"), (after.get("gis") or {}).get("features")),
    }
    for table in sorted(set((before.get("dwh") or {}).get("counts", {})) | set((after.get("dwh") or {}).get("counts", {}))):
        keys[f"dwh.{table}"] = ((before.get("dwh") or {}).get("counts", {}).get(table),
                                (after.get("dwh") or {}).get("counts", {}).get(table))
    return {key: right - left if isinstance(left, int) and isinstance(right, int) else None
            for key, (left, right) in keys.items()}


def publish_snapshot(job_id: str | int, before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    payload = {
        "snapshot_id": f"snapshot_{uuid.uuid4().hex}",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "latest_ingestion_job_id": job_id,
        "stores": after,
        "deltas": _deltas(before, after),
    }
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = SNAPSHOT_PATH.with_name(SNAPSHOT_PATH.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, SNAPSHOT_PATH)
    return payload


def read_snapshot() -> dict[str, Any]:
    try:
        return json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {"snapshot_id": None, "created_at": None,
                "latest_ingestion_job_id": None, "stores": collect_counts(), "deltas": {}}
