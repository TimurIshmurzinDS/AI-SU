"""Discover and process bounded annual EO scenes for canonical water objects.

The batch is resumable because scene, run and observation identifiers are
content-addressed by the EO service.  Every failure is persisted as a
machine-readable blocker instead of aborting the remaining entities.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import text

from backend.analytics.service import engine
from backend.eo.config import load_eo_config
from backend.eo.catalog import catalog
from backend.eo.imports import discover_copernicus, process_import
from backend.eo.provider import CopernicusDataSpaceAdapter


SPATIAL = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "spatial_representations"
AUDIT = ROOT / "data" / "derived_gis" / "eo_entity_batch"
IRI_PREFIX = "https://aiforenergy.kz/id/entity/"


def _eligible_entities() -> list[dict[str, str]]:
    zone_ids: set[str] = set()
    for path in SPATIAL.glob("*.json"):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("validation_status") != "VALIDATED":
            continue
        if row.get("geometry_role") not in {"EO_ANALYSIS_ZONE", "PHYSICAL_GEOMETRY"}:
            continue
        iri = str(row.get("canonical_entity_iri") or "")
        if iri.startswith(IRI_PREFIX):
            zone_ids.add(iri.removeprefix(IRI_PREFIX))
    database = engine()
    try:
        with database.connect() as connection:
            rows = connection.execute(text("""
              SELECT e.entity_id,e.canonical_name,e.entity_type
              FROM dim_entity e
              JOIN bridge_hydro_scope_entity s ON s.entity_id=e.entity_id
              WHERE e.entity_type IN ('river','lake','reservoir')
                AND NOT (e.metadata ? 'canonical_redirect_to')
              ORDER BY e.entity_type,e.canonical_name,e.entity_id
            """)).mappings().all()
        return [dict(row) for row in rows if row["entity_id"] in zone_ids]
    finally:
        database.dispose()


def run(
    *, years: list[int], entity_ids: set[str], max_entities: int | None,
    process: bool, throttle_seconds: float, season_start: str, season_end: str,
) -> dict[str, Any]:
    config = load_eo_config()
    provider = CopernicusDataSpaceAdapter(enabled=config.enabled, config=config)
    entities = _eligible_entities()
    if entity_ids:
        entities = [row for row in entities if row["entity_id"] in entity_ids]
    if max_entities is not None:
        entities = entities[:max_entities]
    AUDIT.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []
    for entity in entities:
        iri = IRI_PREFIX + entity["entity_id"]
        for year in years:
            window_start = date.fromisoformat(f"{year}-{season_start}")
            window_end = min(
                date.fromisoformat(f"{year}-{season_end}"),
                datetime.now(timezone.utc).date(),
            )
            item: dict[str, Any] = {
                **entity,
                "year": year,
                "window_start": window_start.isoformat(),
                "window_end": window_end.isoformat(),
                "attempted_at": datetime.now(timezone.utc).isoformat(),
                "state": "PENDING",
            }
            try:
                current_rows, _ = catalog.observations(entity_id=iri, limit=500)
                existing_rows = [
                    row for row in current_rows
                    if window_start.isoformat() <= str(row.get("acquisition_datetime") or "")[:10]
                    <= window_end.isoformat()
                ]
                if existing_rows:
                    item.update({
                        "state": "COMPLETED",
                        "cache": "RESUME_HIT",
                        "observation_count": len(existing_rows),
                        "processing_run_ids": sorted({
                            str(row.get("processing_run_id")) for row in existing_rows
                            if row.get("processing_run_id")
                        }),
                    })
                    results.append(item)
                    audit_path = AUDIT / f"{entity['entity_id']}-{year}.json"
                    audit_path.write_text(
                        json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8"
                    )
                    continue
                scenes = discover_copernicus(
                    entity_iri=iri,
                    start=window_start.isoformat(),
                    end=window_end.isoformat(),
                    limit=2,
                    provider=provider,
                )
                # CDSE returns a bounded ranked page, commonly concentrated at
                # the end of a long interval. Add one earlier half-season page
                # so cloud/no-data failures do not masquerade as annual source
                # absence. Each provider request still respects the two-scene
                # public discovery contract.
                midpoint = window_start + timedelta(
                    days=max(1, (window_end - window_start).days // 2)
                )
                earlier = discover_copernicus(
                    entity_iri=iri,
                    start=window_start.isoformat(),
                    end=midpoint.isoformat(),
                    limit=2,
                    provider=provider,
                )
                seen_scene_ids = {row["scene_id"] for row in scenes}
                scenes.extend(
                    row for row in earlier if row["scene_id"] not in seen_scene_ids
                )
                item["discovered_scene_count"] = len(scenes)
                item["scene_ids"] = [row["scene_id"] for row in scenes]
                if not scenes:
                    item.update(state="BLOCKED", blocker="NO_SCENE_IN_BOUNDED_WINDOW")
                elif not process:
                    item["state"] = "DISCOVERED"
                else:
                    attempts: list[dict[str, Any]] = []
                    for selected in scenes:
                        try:
                            output = process_import(
                                preview_id=None,
                                scene_id=selected["scene_id"],
                                config={"entity_iri": iri, "threshold": 0.0},
                                provider=provider,
                            )
                            run = output.get("run") or {}
                            observations = output.get("observations") or []
                            usable = run.get("quality_status") == "USABLE" and bool(observations)
                            attempt = {
                                "scene_id": selected["scene_id"],
                                "state": output.get("state"),
                                "quality_status": run.get("quality_status"),
                                "blocker": run.get("blocker_code"),
                                "observation_count": len(observations),
                            }
                            attempts.append(attempt)
                            if not usable:
                                continue
                            item.update({
                                "state": output["state"],
                                "selected_scene_id": selected["scene_id"],
                                "cache": output.get("cache"),
                                "processing_run_id": run.get("processing_run_id"),
                                "observation_count": len(observations),
                                "publication_state": (output.get("publication") or {}).get("state"),
                            })
                            break
                        except Exception as scene_exc:
                            attempts.append({
                                "scene_id": selected["scene_id"],
                                "state": "BLOCKED",
                                "blocker": str(scene_exc) or type(scene_exc).__name__,
                                "error_type": type(scene_exc).__name__,
                            })
                    item["attempts"] = attempts
                    if item["state"] == "PENDING":
                        item.update(
                            state="BLOCKED",
                            blocker="ALL_DISCOVERED_SCENES_UNUSABLE",
                        )
            except Exception as exc:
                item.update({
                    "state": "BLOCKED",
                    "blocker": str(exc) or type(exc).__name__,
                    "error_type": type(exc).__name__,
                })
            results.append(item)
            audit_path = AUDIT / f"{entity['entity_id']}-{year}.json"
            audit_path.write_text(json.dumps(item, ensure_ascii=False, indent=2), encoding="utf-8")
            if throttle_seconds > 0:
                time.sleep(throttle_seconds)
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "provider_enabled": config.enabled,
        "entities": len(entities),
        "entity_year_windows": len(results),
        "completed": sum(row["state"] == "COMPLETED" for row in results),
        "partial": sum(row["state"] == "PARTIAL" for row in results),
        "discovered_only": sum(row["state"] == "DISCOVERED" for row in results),
        "blocked": sum(row["state"] == "BLOCKED" for row in results),
        "results": results,
    }
    (AUDIT / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--year", type=int, action="append", dest="years")
    parser.add_argument("--entity-id", action="append", default=[])
    parser.add_argument("--max-entities", type=int)
    parser.add_argument("--process", action="store_true")
    parser.add_argument("--throttle-seconds", type=float, default=0.5)
    parser.add_argument("--season-start", default="06-01")
    parser.add_argument("--season-end", default="09-30")
    args = parser.parse_args()
    years = sorted(set(args.years or [2024, 2025, 2026]))
    if any(year < 2015 or year > datetime.now(timezone.utc).year for year in years):
        raise SystemExit("year outside supported bounded range")
    try:
        if date.fromisoformat(f"2000-{args.season_start}") > date.fromisoformat(
            f"2000-{args.season_end}"
        ):
            raise ValueError
    except ValueError:
        raise SystemExit("invalid seasonal window; use MM-DD with start <= end") from None
    result = run(
        years=years,
        entity_ids=set(args.entity_id),
        max_entities=args.max_entities,
        process=args.process,
        throttle_seconds=max(0.0, args.throttle_seconds),
        season_start=args.season_start,
        season_end=args.season_end,
    )
    print(json.dumps({key: value for key, value in result.items() if key != "results"},
                     ensure_ascii=False, indent=2))
    return 0 if result["blocked"] == 0 and result["partial"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
