"""Read already-published EO evidence for Agent Hub; never start a job implicitly."""
from __future__ import annotations

from backend.analytics import service as graph_service
from backend.agent_hub.adaptive_evidence import (
    EpistemicType, EvidenceItem, EvidenceType, StoreType, TimeRange,
)
from .catalog import catalog
from . import service as eo_service


def collect_eo_for_agent(question: str, demand: dict, requirements: list) -> tuple[dict, list, dict[str, str]]:
    eo_requirements = [item for item in requirements if item.type == EvidenceType.EARTH_OBSERVATION]
    if not eo_requirements:
        return {}, [], {}
    missing = {item.id: "PUBLISHED_EO_OBSERVATION_NOT_FOUND" for item in eo_requirements}
    names = [str(name).strip() for name in demand.get("entities") or [] if str(name).strip()]
    if not names or len(names) > 2:
        return {"state": "PARTIAL", "reason": "ONE_OR_TWO_CANONICAL_ENTITIES_REQUIRED"}, [], missing
    try:
        resolved = []
        for name in names[:2]:
            matches = graph_service.graph_search(name, limit=5)["results"]
            reservoirs = [item for item in matches if any(kind in item.get("type", "").casefold()
                          for kind in ("reservoir", "lake"))]
            candidates = reservoirs or matches
            if len(candidates) != 1:
                return {"state": "PARTIAL", "reason": "ENTITY_AMBIGUOUS_OR_NOT_FOUND",
                        "query": name, "candidate_count": len(candidates)}, [], missing
            resolved.append(candidates[0]["iri"])
        period = eo_requirements[0].period
        start = period.start[:10] if period and period.start else None
        end = period.end[:10] if period and period.end else None
        evidence = []
        trace_rows = []
        for index, iri in enumerate(resolved):
            # Reading published evidence still requires the currently approved,
            # bounded AOI; this check never starts discovery or processing.
            eo_service.resolve_canonical_aoi(iri)
            rows, _ = catalog.observations(entity_id=iri, start=start, end=end, limit=500)
            # Keep at most two source scenes per object and use the water-area
            # metric when available; other metrics remain linked in metadata.
            scene_ids = []
            for row in rows:
                if row["scene_id"] not in scene_ids:
                    scene_ids.append(row["scene_id"])
            scene_ids = scene_ids[:2]
            selected = [row for row in rows if row["scene_id"] in scene_ids]
            area_rows = [row for row in selected if row["metric"] == "water_area_valid_aoi_km2"]
            if not area_rows:
                continue
            requirement = eo_requirements[min(index, len(eo_requirements) - 1)]
            related = [item for item in requirements if item.type in {
                EvidenceType.SPATIAL, EvidenceType.TEMPORAL, EvidenceType.PROVENANCE,
            } or (item.type == EvidenceType.NUMERIC and item.parameter == "surface_water_area")]
            evidence.append(EvidenceItem(
                evidence_id=f"ev-eo-published-{area_rows[0]['observation_id']}",
                requirement_id=requirement.id, requirement_ids=tuple([requirement.id] + [item.id for item in related]),
                supported_evidence_types=tuple([EvidenceType.EARTH_OBSERVATION] + [item.type for item in related]),
                store=StoreType.EO, evidence_type=EvidenceType.EARTH_OBSERVATION,
                epistemic_type=EpistemicType.COMPUTED, canonical_entity_id=iri,
                value={"observations": area_rows, "scene_limit": 2}, unit="km2",
                time_range=TimeRange(min(row["acquisition_datetime"] for row in area_rows),
                                     max(row["acquisition_datetime"] for row in area_rows)),
                source_id="published_eo_catalog", source_record_id=area_rows[0]["scene_id"],
                retrieval_step_id="step-eo", observed_at=area_rows[-1]["acquisition_datetime"],
                metadata={"derived": True, "scientific_validation_status": "COMPUTED_UNVALIDATED",
                          "quality_statuses": sorted({row["quality_status"] for row in area_rows}),
                          "aoi_spatial_ids": sorted({row["aoi_spatial_id"] for row in area_rows}),
                          "no_processing_job_started": True},
            ))
            trace_rows.extend(area_rows)
        if evidence:
            return {"state": "COMPLETED", "source": "published_eo_catalog",
                    "entity_count": len(resolved), "scene_count": len({row['scene_id'] for row in trace_rows}),
                    "observation_count": len(trace_rows), "network_calls": 0,
                    "processing_jobs_started": 0}, evidence, {}
        return {"state": "PARTIAL", "reason": "PUBLISHED_EO_OBSERVATION_NOT_FOUND",
                "entity_ids": resolved, "network_calls": 0, "processing_jobs_started": 0}, [], missing
    except Exception as exc:
        reason = str(exc)[:180] if isinstance(exc, (ValueError, RuntimeError, OSError)) else "EO_CATALOG_READ_ERROR"
        return {"state": "PARTIAL", "reason": reason, "network_calls": 0,
                "processing_jobs_started": 0}, [], {item.id: reason for item in eo_requirements}
