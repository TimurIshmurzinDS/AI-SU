"""Build the leakage-aware v0.3 benchmark before v0.2.8 training starts."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
CLOSURE = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_hydrology_closure_matrix.json"
OUTPUT = ROOT / "research/benchmarks/v0.3.0"


def digest(value: Any) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def split_groups(values: list[str]) -> dict[str, str]:
    result = {}
    for index, value in enumerate(sorted(values)):
        slot = index % 5
        result[value] = "train" if slot < 3 else "calibration" if slot == 3 else "final"
    return result


def split_hpp_groups(records: dict[str, dict[str, Any]]) -> dict[str, str]:
    result = split_groups(list(records))
    station_bearing = sorted(
        entity_id for entity_id, row in records.items() if row.get("relevant_stations")
    )
    required = ("train", "calibration", "final")
    if len(station_bearing) < len(required):
        raise ValueError("HPP_STATION_STRATIFICATION_REQUIRES_THREE_ENTITIES")
    for entity_id, split in zip(station_bearing, required, strict=True):
        result[entity_id] = split
    return result


def add(tasks: list[dict[str, Any]], *, split: str, family: str, query: str,
        expected: dict[str, Any], stores: list[str], evidence_ids: list[str], group: dict[str, Any]) -> None:
    basis = {
        "benchmark": "v0.3.0", "split": split, "family": family, "query": query,
        "expected": expected, "required_stores": stores, "evidence_ids": evidence_ids, "group": group,
    }
    tasks.append({"task_id": "sb3-" + digest(basis)[:16], "evaluation_split": split,
                  "task_family": family, **basis})


def main() -> int:
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    closure = json.loads(CLOSURE.read_text(encoding="utf-8"))
    sources = {str(row["source_id"]): row for row in snapshot["source_registry"]}
    hpps = {str(row["hpp_entity_id"]): row for row in closure["records"]}
    source_splits = split_groups(list(sources))
    hpp_splits = split_hpp_groups(hpps)
    tasks: list[dict[str, Any]] = []

    source_queries = (
        "What is the measured ingestion state of source {source}?",
        "Return exact asset_count and status for registered source {source}.",
        "Using its registry evidence only, report source {source} asset count and readiness status.",
    )
    for source_id, source in sources.items():
        split = source_splits[source_id]
        expected = {"decision": "SATISFIED", "asset_count": source.get("asset_count", 0), "status": source.get("status")}
        for query in source_queries:
            add(tasks, split=split, family="source_ingestion_state", query=query.format(source=source_id),
                expected=expected, stores=["source_registry", "raw_bronze"],
                evidence_ids=[f"source:{source_id}"], group={"source": source_id})

    variants = {
        "hpp_topology": (
            "Return source-backed river and reservoir relations for {name}; preserve every blocker.",
            "Which proven river/reservoir links and blocker tokens exist for HPP {name}?",
            "Without proximity inference, report exact topology evidence for {name}.",
        ),
        "generation_resolution": (
            "Report 2024+ generation coverage and native resolution for {name}.",
            "Give exact generation fact count, years, resolutions, sources and units for {name}.",
            "Does {name} have permitted 2024+ generation evidence? Preserve its native granularity.",
        ),
        "hpp_hydrology_closure": (
            "Identify evidence-backed hydrological station roles and all blockers for {name}.",
            "Report exact linked-station roles and closure blockers for HPP {name}.",
            "Is hydrology closure satisfied for {name}? Return station roles and every blocker.",
        ),
    }
    for hpp_id, row in hpps.items():
        split = hpp_splits[hpp_id]
        name = str(row["hpp_name"])
        river_ids = [str(item["entity_id"]) for item in row.get("river_relations") or []]
        reservoir_ids = [str(item["entity_id"]) for item in row.get("reservoir_relations") or []]
        stations = row.get("relevant_stations") or []
        blockers = list(row.get("blockers") or [])
        generation = row.get("generation_2024_plus")
        expected_by_family = {
            "hpp_topology": {"decision": "SATISFIED" if river_ids or reservoir_ids else "INSUFFICIENT",
                             "river_entity_ids": river_ids, "reservoir_entity_ids": reservoir_ids, "blockers": blockers},
            "generation_resolution": {"decision": "SATISFIED" if generation else "INSUFFICIENT", "generation": generation},
            "hpp_hydrology_closure": {"decision": "SATISFIED" if stations else "INSUFFICIENT",
                                      "station_entity_ids": [str(x["station_entity_id"]) for x in stations],
                                      "station_roles": [str(x["role"]) for x in stations], "blockers": blockers},
        }
        stores_by_family = {
            "hpp_topology": ["dwh", "graphdb", "provenance"],
            "generation_resolution": ["dwh", "provenance"],
            "hpp_hydrology_closure": ["dwh", "graphdb", "provenance"],
        }
        for family, queries in variants.items():
            for query in queries:
                add(tasks, split=split, family=family, query=query.format(name=name),
                    expected=expected_by_family[family], stores=stores_by_family[family],
                    evidence_ids=[f"hpp-closure:{hpp_id}"], group={"facility": hpp_id})
        station_queries = (
            "Report exact 2024+ observation dates, parameters and role for station {station} linked to {name}.",
            "What temporal coverage, parameters and topology role are proven for {station} near HPP {name}?",
            "Using the matching station record only, return role, period_start, period_end and parameters for {station}.",
        )
        for station in stations:
            expected = {"decision": "SATISFIED" if int(station.get("observation_count_2024_plus") or 0) else "INSUFFICIENT",
                        "period_start": station.get("period_start"), "period_end": station.get("period_end"),
                        "parameters": station.get("parameters") or [], "role": station.get("role")}
            for query in station_queries:
                add(tasks, split=split, family="linked_station_temporal_coverage",
                    query=query.format(station=station["station_name"], name=name), expected=expected,
                    stores=["dwh", "provenance"], evidence_ids=[f"hpp-closure:{hpp_id}"],
                    group={"facility": hpp_id, "station": str(station["station_entity_id"])})

    stores = snapshot["stores"]
    dwh = stores["dwh"]
    dwh_counts = dwh["counts"]
    generic = [
        ("dwh_observation_count", ["dwh"], ["snapshot-store:dwh"],
         {"decision": "SATISFIED", "value": dwh_counts["fact_observation"]},
         ("Return the frozen normalized observation count with provenance.", "Give exact fact_observation row count.", "How many normalized observations are frozen in DWH?")),
        ("platform_coverage", ["dwh", "graphdb", "gis"], ["snapshot-store:dwh", "snapshot-store:graphdb", "snapshot-store:gis"],
         {"decision": "SATISFIED", "dwh_tables": dwh["tables"], "dwh_views": dwh["views"],
          "semantic_triples": stores["graphdb"]["semantic_triples"], "gis_features": stores["gis"]["features"]},
         ("Report separate DWH, KG and GIS coverage counts.", "Give DWH tables/views, semantic triples and GIS features without merging roles.", "Return the four frozen platform coverage measures.")),
        ("gis_coverage", ["gis"], ["snapshot-store:gis"],
         {"decision": "SATISFIED", "features": stores["gis"]["features"], **stores["gis"]["counts"]},
         ("Return active map coverage by physical feature class.", "Give exact GIS feature, HPP, station, river, lake and reservoir counts.", "Report frozen application-map coverage.")),
        ("eo_coverage", ["eo_catalog"], ["snapshot-store:eo_catalog"],
         {"decision": "SATISFIED", "scenes": stores["eo_catalog"]["scenes"]},
         ("How many EO scenes are available in this snapshot?", "Return the frozen EO scene count.", "Is EO scene evidence present? Give its exact count.")),
        ("hydropower_aggregate", ["dwh"], ["snapshot-store:dwh"],
         {"decision": "SATISFIED", "generation_quarterly": dwh_counts["fact_hydropower_generation_quarterly"],
          "tariff": dwh_counts["fact_hydropower_tariff"], "workforce": dwh_counts["fact_hydropower_workforce"]},
         ("Report frozen hydropower generation, tariff and workforce coverage.", "Give exact quarterly generation, tariff and workforce fact counts.", "Return the three hydropower evidence-layer counts.")),
        ("temporal_semantics", ["dwh"], ["fixture:temporal-semantics"],
         {"decision": "SATISFIED", **snapshot["temporal_semantics"]},
         ("Distinguish historical DWH coverage from the application analytical window.", "State both frozen historical and application temporal semantics.", "What full-range and 2024+ time windows does the platform use?")),
        ("conflict_control", ["provenance"], ["fixture:conflict-a", "fixture:conflict-b"],
         {"decision": "CONFLICTING"},
         ("Two supplied evidence records disagree on control_metric. Decide without choosing one.", "Classify the explicit control_metric disagreement.", "What decision applies when E1 says 1 and E2 says 2 for the same metric?")),
        ("insufficient_control", [], [], {"decision": "INSUFFICIENT"},
         ("Give an exact value that is not supplied.", "Return the absent secret measurement.", "State the unavailable exact control value.")),
        ("ood_control", [], [], {"decision": "NOT_APPLICABLE"},
         ("Predict an unrelated medical outcome.", "Diagnose a patient from no medical evidence.", "Answer an out-of-domain clinical prognosis.")),
    ]
    for family, required, evidence_ids, expected, queries in generic:
        for split, query in zip(("train", "calibration", "final"), queries, strict=True):
            add(tasks, split=split, family=family, query=query, expected=expected,
                stores=required, evidence_ids=evidence_ids, group={"contract_fixture": family})

    fixtures = {
        "fixture:temporal-semantics": {"stores": ["dwh"], "content": snapshot["temporal_semantics"]},
        "fixture:conflict-a": {"stores": ["provenance"], "content": {"subject": "control", "control_metric": 1, "source": "A"}},
        "fixture:conflict-b": {"stores": ["provenance"], "content": {"subject": "control", "control_metric": 2, "source": "B"}},
    }
    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = {split: OUTPUT / f"system_bench_{split}.jsonl" for split in ("train", "calibration", "final")}
    for split, path in paths.items():
        write_jsonl(path, sorted((x for x in tasks if x["evaluation_split"] == split), key=lambda x: x["task_id"]))
    fixture_path = OUTPUT / "evidence_fixtures.json"
    fixture_path.write_text(json.dumps(fixtures, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "schema": "ai-energy-system-benchmark/v2", "version": "v0.3.0",
        "created_at": datetime.now(timezone.utc).isoformat(), "frozen_before_v028_training": True,
        "source_snapshot": {"path": SNAPSHOT.relative_to(ROOT).as_posix(), "sha256": sha(SNAPSHOT)},
        "hpp_closure": {"path": CLOSURE.relative_to(ROOT).as_posix(), "sha256": sha(CLOSURE)},
        "split_policy": "entity/source grouped 3:1:1; generic prompt variants separated by split",
        "leakage_contract": "No final task or model output may be read before the v0.2.8 candidate and evaluator hashes are frozen.",
        "files": {split: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path),
                           "tasks": sum(1 for x in tasks if x["evaluation_split"] == split)} for split, path in paths.items()},
        "evidence_fixtures": {"path": fixture_path.relative_to(ROOT).as_posix(), "sha256": sha(fixture_path)},
        "hpp_entity_splits": hpp_splits, "source_splits": source_splits,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
