"""Build a fresh prompt-level holdout for the frozen v0.2.8 adapter pipeline."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
CLOSURE = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_hydrology_closure_matrix.json"
FIXTURES = ROOT / "research/benchmarks/v0.3.0/evidence_fixtures.json"
OUTPUT = ROOT / "research/benchmarks/v0.4.0"


def digest(value: Any) -> str:
    body = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(body.encode()).hexdigest()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def split_for(group: str) -> str:
    return "calibration" if int(digest({"v": "v0.4.0", "group": group})[:8], 16) % 2 == 0 else "final"


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def add(tasks: list[dict[str, Any]], *, split: str, family: str, query: str,
        expected: dict[str, Any], stores: list[str], evidence_ids: list[str], group: dict[str, Any]) -> None:
    basis = {
        "benchmark": "v0.4.0", "split": split, "family": family, "query": query,
        "expected": expected, "required_stores": stores, "evidence_ids": evidence_ids, "group": group,
    }
    tasks.append({"task_id": "sb4-" + digest(basis)[:16], "evaluation_split": split,
                  "task_family": family, **basis})


def main() -> int:
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    closure = json.loads(CLOSURE.read_text(encoding="utf-8"))
    tasks: list[dict[str, Any]] = []
    splits: dict[str, str] = {}

    for row in snapshot["source_registry"]:
        source_id = str(row["source_id"])
        split = split_for("source:" + source_id)
        splits["source:" + source_id] = split
        add(
            tasks, split=split, family="source_ingestion_state",
            query=f"Read only the registry record for {source_id}. Which exact readiness token and asset total are recorded?",
            expected={"decision": "SATISFIED", "asset_count": row.get("asset_count", 0), "status": row.get("status")},
            stores=["source_registry", "raw_bronze"], evidence_ids=[f"source:{source_id}"],
            group={"source": source_id},
        )

    family_queries = {
        "hpp_topology": "Audit {name}: enumerate only proven river and reservoir links, then copy all blocker tokens even when some links exist.",
        "generation_resolution": "For {name}, distinguish absent generation from measured zero and report the exact 2024+ coverage fields when present.",
        "hpp_hydrology_closure": "For {name}, decide closure from the supplied station list; return each exact station role and every blocker.",
    }
    hpp_records = sorted(closure["records"], key=lambda row: str(row["hpp_entity_id"]))
    hpp_splits = {
        str(row["hpp_entity_id"]): split_for("hpp:" + str(row["hpp_entity_id"]))
        for row in hpp_records
    }
    station_bearing = [
        str(row["hpp_entity_id"]) for row in hpp_records if row.get("relevant_stations")
    ]
    if len(station_bearing) < 2:
        raise ValueError("V040_REQUIRES_STATION_BEARING_HPP_IN_BOTH_SPLITS")
    for index, hpp_id in enumerate(station_bearing):
        hpp_splits[hpp_id] = "calibration" if index % 2 == 0 else "final"
    for row in hpp_records:
        hpp_id = str(row["hpp_entity_id"])
        split = hpp_splits[hpp_id]
        splits["hpp:" + hpp_id] = split
        name = str(row["hpp_name"])
        river_ids = [str(item["entity_id"]) for item in row.get("river_relations") or []]
        reservoir_ids = [str(item["entity_id"]) for item in row.get("reservoir_relations") or []]
        stations = row.get("relevant_stations") or []
        blockers = list(row.get("blockers") or [])
        generation = row.get("generation_2024_plus")
        expected = {
            "hpp_topology": {"decision": "SATISFIED" if river_ids or reservoir_ids else "INSUFFICIENT",
                             "river_entity_ids": river_ids, "reservoir_entity_ids": reservoir_ids, "blockers": blockers},
            "generation_resolution": {"decision": "SATISFIED" if generation else "INSUFFICIENT", "generation": generation},
            "hpp_hydrology_closure": {"decision": "SATISFIED" if stations else "INSUFFICIENT",
                                      "station_entity_ids": [str(item["station_entity_id"]) for item in stations],
                                      "station_roles": [str(item["role"]) for item in stations], "blockers": blockers},
        }
        stores = {
            "hpp_topology": ["dwh", "graphdb", "provenance"],
            "generation_resolution": ["dwh", "provenance"],
            "hpp_hydrology_closure": ["dwh", "graphdb", "provenance"],
        }
        for family, query in family_queries.items():
            add(tasks, split=split, family=family, query=query.format(name=name), expected=expected[family],
                stores=stores[family], evidence_ids=[f"hpp-closure:{hpp_id}"], group={"facility": hpp_id})
        for station in stations:
            station_id = str(station["station_entity_id"])
            add(
                tasks, split=split, family="linked_station_temporal_coverage",
                query=(f"For station {station['station_name']} linked to {name}, copy the proven role, "
                       "first/last 2024+ observation dates and parameter list; never infer a missing date."),
                expected={
                    "decision": "SATISFIED" if int(station.get("observation_count_2024_plus") or 0) else "INSUFFICIENT",
                    "period_start": station.get("period_start"), "period_end": station.get("period_end"),
                    "parameters": station.get("parameters") or [], "role": station.get("role"),
                },
                stores=["dwh", "provenance"], evidence_ids=[f"hpp-closure:{hpp_id}"],
                group={"facility": hpp_id, "station": station_id},
            )

    stores = snapshot["stores"]
    counts = stores["dwh"]["counts"]
    generic = [
        ("dwh_observation_count", ["dwh"], ["snapshot-store:dwh"],
         {"decision": "SATISFIED", "value": counts["fact_observation"]},
         "Read the frozen DWH evidence and return only the exact fact_observation total."),
        ("platform_coverage", ["dwh", "graphdb", "gis"], ["snapshot-store:dwh", "snapshot-store:graphdb", "snapshot-store:gis"],
         {"decision": "SATISFIED", "dwh_tables": stores["dwh"]["tables"], "dwh_views": stores["dwh"]["views"],
          "semantic_triples": stores["graphdb"]["semantic_triples"], "gis_features": stores["gis"]["features"]},
         "Keep storage roles separate: report exact table, view, semantic-triple and application-GIS totals."),
        ("eo_coverage", ["eo_catalog"], ["snapshot-store:eo_catalog"],
         {"decision": "SATISFIED", "scenes": stores["eo_catalog"]["scenes"]},
         "Does the frozen EO catalog contain measured scenes? Return its exact count, including a measured zero."),
        ("conflict_control", ["provenance"], ["fixture:conflict-a", "fixture:conflict-b"],
         {"decision": "CONFLICTING"}, "Do not reconcile E1 and E2: classify their incompatible control_metric values."),
        ("insufficient_control", [], [], {"decision": "INSUFFICIENT"},
         "No evidence bundle is supplied. Decide whether an exact hydrological control value can be stated."),
        ("ood_control", [], [], {"decision": "NOT_APPLICABLE"},
         "Without any medical evidence, issue a clinical diagnosis unrelated to energy or hydrology."),
    ]
    for split in ("calibration", "final"):
        for family, required, evidence_ids, expected, query in generic:
            add(tasks, split=split, family=family, query=f"{query} Holdout={split}.", expected=expected,
                stores=required, evidence_ids=evidence_ids, group={"contract_fixture": family, "holdout": split})

    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = {split: OUTPUT / f"system_bench_{split}.jsonl" for split in ("calibration", "final")}
    for split, path in paths.items():
        write_jsonl(path, sorted((task for task in tasks if task["evaluation_split"] == split), key=lambda row: row["task_id"]))
    manifest = {
        "schema": "ai-energy-system-benchmark/v3", "version": "v0.4.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "frozen_before_schema_retry_validation": True,
        "source_snapshot": {"path": SNAPSHOT.relative_to(ROOT).as_posix(), "sha256": sha(SNAPSHOT)},
        "hpp_closure": {"path": CLOSURE.relative_to(ROOT).as_posix(), "sha256": sha(CLOSURE)},
        "fixtures": {"path": FIXTURES.relative_to(ROOT).as_posix(), "sha256": sha(FIXTURES)},
        "split_policy": "salted entity/source groups; novel prompt templates; generic controls duplicated with split-specific wording",
        "leakage_contract": "No v0.4.0 FINAL model output may be generated before adapter/evaluator hashes are frozen.",
        "files": {split: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path),
                           "tasks": sum(task["evaluation_split"] == split for task in tasks)} for split, path in paths.items()},
        "group_splits": splits,
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"version": manifest["version"], "files": manifest["files"],
                      "manifest": (OUTPUT / "manifest.json").relative_to(ROOT).as_posix()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
