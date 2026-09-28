"""Create SFT v0.2.1 from frozen v0.2 plus frozen HPP-hydrology evidence.

No source ingestion or fact synthesis occurs here.  The script only renders
existing source-backed relations in additional task forms and recomputes
connected-component splits across every referenced entity/document.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from sqlalchemy import text


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine  # noqa: E402
BASE = ROOT / "research/snapshots/v0.2/sft"
BASE_SNAPSHOT_MANIFEST = ROOT / "research/snapshots/v0.2/manifest.json"
CLOSURE = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_hydrology_closure_matrix.json"
ASSERTIONS = ROOT / "AI-For-Energy-parser/storage/canonical/semantic/assertions.jsonl"
RELATION_LINEAGE = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_relation_source_assets.json"
BRONZE_MANIFESTS = ROOT / "AI-For-Energy-parser/storage/bronze/manifests"
OUTPUT = ROOT / "research/datasets/sft-v0.2.1"
BENCHMARK_MANIFEST = ROOT / "research/benchmarks/v0.2.1/manifest.json"
SNAPSHOT_ID = "research-v0.2-9a38b76d8f5d0228"
PLACEHOLDER_ASSET_IDS = {"artifact", "unknown", "canonical-registry"}
SYSTEM = (
    "Ты — ассистент исследовательской платформы AI-SU по Или-Балхашскому "
    "бассейну. Отвечай только по приведённому проверяемому факту, сохраняй "
    "единицы измерения и указывай provenance. Не выдумывай отсутствующие данные."
)

RELATION_ASSERTIONS: dict[str, dict[str, Any]] = {}
SOURCE_ASSETS: dict[str, dict[str, Any]] = {}
SOURCE_KEY_ASSETS: dict[str, dict[str, Any]] = {}
ASSOCIATION_ARTIFACT: Path | None = None


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def load_lineage() -> None:
    global RELATION_ASSERTIONS, SOURCE_ASSETS, SOURCE_KEY_ASSETS
    assertions = read_jsonl(ASSERTIONS)
    RELATION_ASSERTIONS = {str(row["relation_id"]): row for row in assertions}
    SOURCE_ASSETS = {}
    for path in BRONZE_MANIFESTS.rglob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        asset_id = str(row.get("asset_id") or "")
        if asset_id:
            SOURCE_ASSETS[asset_id] = row
    lineage = json.loads(RELATION_LINEAGE.read_text(encoding="utf-8"))
    SOURCE_KEY_ASSETS = dict(lineage.get("entries") or {})


def artifact_evidence(path: Path, evidence_id: str, kind: str) -> dict[str, Any]:
    return {
        "fact_id": evidence_id,
        "evidence_id": evidence_id,
        "artifact_kind": kind,
        "artifact_path": path.relative_to(ROOT).as_posix(),
        "artifact_sha256": sha(path),
        "source_locator": path.relative_to(ROOT).as_posix(),
    }


def source_evidence(evidence_id: str) -> dict[str, Any] | None:
    assertion = RELATION_ASSERTIONS.get(evidence_id)
    assertion_id = None
    asset_id = evidence_id if evidence_id.startswith("asset_") else None
    if assertion:
        assertion_id = str(assertion["assertion_id"])
        asset_id = str(assertion.get("asset_id") or "")
        if asset_id.startswith("web:"):
            mapped = SOURCE_KEY_ASSETS.get(asset_id)
            if not mapped:
                raise RuntimeError(f"No immutable SourceAsset mapping for {asset_id}")
            asset_id = str(mapped["asset_id"])
    asset = SOURCE_ASSETS.get(str(asset_id or ""))
    if not asset:
        return None
    locator = (
        (assertion or {}).get("metadata", {}).get("source_url")
        or asset.get("source_url")
        or asset.get("stored_path")
    )
    return {
        "fact_id": evidence_id,
        "asset_id": asset_id,
        "evidence_id": assertion_id or evidence_id,
        "source_id": asset.get("source_name"),
        "source_locator": locator,
        "source_sha256": asset.get("sha256"),
    }


def normalize_frozen_artifact(row: dict[str, Any]) -> dict[str, Any]:
    """Replace legacy pseudo-assets with an immutable parent-snapshot reference."""
    metadata = row.get("metadata") or {}
    has_placeholder = str(metadata.get("asset_id") or "") in PLACEHOLDER_ASSET_IDS
    has_placeholder = has_placeholder or any(
        str(item.get("asset_id") or "") in PLACEHOLDER_ASSET_IDS
        for key in ("evidence_items", "provenance") for item in row.get(key) or []
    )
    if not has_placeholder:
        return row
    artifact = artifact_evidence(
        BASE_SNAPSHOT_MANIFEST,
        str(metadata.get("fact_id") or metadata.get("evidence_id") or "frozen-snapshot-fact"),
        "frozen_research_snapshot",
    )
    for key in ("evidence_items", "provenance"):
        retained = [item for item in row.get(key) or []
                    if str(item.get("asset_id") or "") not in PLACEHOLDER_ASSET_IDS]
        row[key] = [*retained, dict(artifact)]
    if str(metadata.get("asset_id") or "") in PLACEHOLDER_ASSET_IDS:
        metadata["asset_id"] = None
        metadata["source_id"] = None
    # The parent manifest is a dataset-level integrity anchor, not a source
    # document.  Treating it as a split key would collapse unrelated entity
    # components into one giant training component.
    metadata["document_ids"] = sorted({
        str(value) for value in metadata.get("document_ids") or []
        if value and str(value) not in PLACEHOLDER_ASSET_IDS
    })
    metadata["parent_snapshot_id"] = SNAPSHOT_ID
    row["metadata"] = metadata
    return row


def item(*, task_type: str, fact_id: str, query: str, answer: str,
         entity_ids: list[str], evidence_ids: list[str], decision: str,
         requirements: list[str], metadata: dict[str, Any],
         stores: tuple[str, ...]) -> dict[str, Any]:
    sufficiency = "SUFFICIENT" if decision == "ANSWER" else "INSUFFICIENT"
    evidence = []
    for evidence_id in evidence_ids:
        resolved = source_evidence(evidence_id)
        if resolved:
            evidence.append(resolved)
    derived_path = ASSOCIATION_ARTIFACT if task_type == "LAGGED_ASSOCIATION" else CLOSURE
    if derived_path is None or not derived_path.is_file():
        raise RuntimeError(f"Missing frozen derived artifact for {task_type}")
    evidence.append(artifact_evidence(
        derived_path,
        fact_id,
        "dwh_query_result" if task_type == "LAGGED_ASSOCIATION" else "hpp_hydrology_closure",
    ))
    unique = {}
    for row in evidence:
        key = (row.get("asset_id"), row.get("evidence_id"), row.get("artifact_sha256"))
        unique[key] = row
    evidence = list(unique.values())
    source_rows = [row for row in evidence if row.get("asset_id")]
    primary = source_rows[0] if source_rows else {}
    document_ids = sorted({
        str(row.get("asset_id") or row.get("artifact_path"))
        for row in evidence if row.get("asset_id") or row.get("artifact_path")
    })
    return {
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": query},
            {"role": "assistant", "content": answer},
        ],
        "task_type": task_type,
        "requirements": ["basin_only", "2024_plus", "source_grounded", *requirements],
        "resolved_entities": entity_ids,
        "retrieval_plan": [{"store": store, "operation": "retrieve"} for store in stores],
        "evidence_items": evidence,
        "scope": "Ile-Balkhash Basin",
        "sufficiency": sufficiency,
        "decision": decision,
        "grounded_answer": answer,
        "provenance": [dict(row) for row in evidence],
        "metadata": {
            "snapshot_id": SNAPSHOT_ID, "scope": "Ile-Balkhash Basin",
            "entity_id": entity_ids[0], "entity_type": "hydropower_plant",
            "fact_id": fact_id, "source_id": primary.get("source_id"),
            "asset_id": primary.get("asset_id"),
            "evidence_id": primary.get("evidence_id") or fact_id,
            "document_ids": document_ids,
            "observation_date": None, "task_type": task_type, **metadata,
        },
    }


def cross_domain_items(closure: dict[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for record in closure.get("records") or []:
        hpp_id, hpp_name = str(record["hpp_entity_id"]), str(record["hpp_name"])
        rivers = record.get("river_relations") or []
        reservoirs = record.get("reservoir_relations") or []
        stations = record.get("relevant_stations") or []
        blockers = record.get("blockers") or []

        river_ids = [str(row["entity_id"]) for row in rivers]
        river_names = [str(row["name"]) for row in rivers]
        river_evidence = [str(row["relation_id"]) for row in rivers]
        result.append(item(
            task_type="HPP_RIVER_RESOLUTION",
            fact_id=f"xdomain:hpp-river:{hpp_id}",
            query=f"На какой реке source-backed расположен HPP «{hpp_name}»? Не используй proximity.",
            answer=(
                f"Для HPP «{hpp_name}» подтверждена LOCATED_ON связь с: {', '.join(river_names)}."
                if rivers else
                f"Для HPP «{hpp_name}» source-backed river relation отсутствует; blocker: "
                f"{', '.join(blockers) or 'NO_SOURCE_BACKED_HPP_RIVER_RELATION'}."
            ),
            entity_ids=[hpp_id, *river_ids],
            evidence_ids=river_evidence or [f"hpp-closure:{hpp_id}:river-blocker"],
            decision="ANSWER" if rivers else "ABSTAIN",
            requirements=["no_proximity_identity"], metadata={"river_entity_ids": river_ids},
            stores=("dwh", "graphdb", "provenance"),
        ))

        reservoir_ids = [str(row["entity_id"]) for row in reservoirs]
        reservoir_names = [str(row["name"]) for row in reservoirs]
        reservoir_evidence = [str(row["relation_id"]) for row in reservoirs]
        result.append(item(
            task_type="HPP_RESERVOIR_RESOLUTION",
            fact_id=f"xdomain:hpp-reservoir:{hpp_id}",
            query=f"Какое водохранилище source-backed использует HPP «{hpp_name}»?",
            answer=(
                f"Для HPP «{hpp_name}» подтверждена USES_RESERVOIR связь с: {', '.join(reservoir_names)}."
                if reservoirs else
                f"Для HPP «{hpp_name}» source-backed reservoir relation отсутствует; blocker: "
                f"{', '.join(blockers) or 'NO_SOURCE_BACKED_HPP_RESERVOIR_RELATION'}."
            ),
            entity_ids=[hpp_id, *reservoir_ids],
            evidence_ids=reservoir_evidence or [f"hpp-closure:{hpp_id}:reservoir-blocker"],
            decision="ANSWER" if reservoirs else "ABSTAIN", requirements=[],
            metadata={"reservoir_entity_ids": reservoir_ids},
            stores=("dwh", "graphdb", "provenance"),
        ))

        station_ids = [str(row["station_entity_id"]) for row in stations]
        station_names = [str(row["station_name"]) for row in stations]
        station_evidence = [
            str((row.get("link_evidence") or {}).get("station_river_relation", {}).get("relation_id")
                or f"hpp-station:{hpp_id}:{row['station_entity_id']}")
            for row in stations
        ]
        result.append(item(
            task_type="HPP_STATION_SELECTION",
            fact_id=f"xdomain:hpp-stations:{hpp_id}",
            query=f"Какие hydrological stations доказанно релевантны HPP «{hpp_name}»?",
            answer=(
                f"Для HPP «{hpp_name}» по общей source-backed canonical river релевантны: "
                f"{', '.join(station_names)}. Эти связи аналитические, не физическая инфраструктура."
                if stations else
                f"Для HPP «{hpp_name}» доказанные HPP↔station links отсутствуют; blocker: "
                f"{', '.join(blockers) or 'NO_STATION_ON_CONFIRMED_CANONICAL_RIVER'}."
            ),
            entity_ids=[hpp_id, *station_ids],
            evidence_ids=station_evidence or [f"hpp-closure:{hpp_id}:station-blocker"],
            decision="ANSWER" if stations else "ABSTAIN",
            requirements=["shared_source_backed_canonical_river"],
            metadata={"station_entity_ids": station_ids},
            stores=("dwh", "graphdb", "provenance"),
        ))

        generation = record.get("generation_2024_plus")
        for station in stations:
            station_id = str(station["station_entity_id"])
            river_id = str(station["river_entity_id"])
            base_ids = [hpp_id, station_id, river_id]
            relation_ids = [
                str((station.get("link_evidence") or {}).get("hpp_river_relation", {}).get("relation_id")),
                str((station.get("link_evidence") or {}).get("station_river_relation", {}).get("relation_id")),
            ]
            relation_ids = [value for value in relation_ids if value and value != "None"]
            start, end = station.get("period_start"), station.get("period_end")
            parameters = list(station.get("parameters") or [])
            role = str(station.get("role") or "UNKNOWN_RELATIVE_POSITION")
            has_period = bool(start and end)
            result.append(item(
                task_type="TEMPORAL_OVERLAP",
                fact_id=f"xdomain:overlap:{hpp_id}:{station_id}",
                query=(f"Какое 2024+ hydrology окно доступно для station «{station['station_name']}» "
                       f"в связи с HPP «{hpp_name}»?"),
                answer=(
                    f"Hydrology evidence доступно за {start}–{end}; role={role}; "
                    f"parameters={', '.join(parameters)}."
                    if has_period else
                    f"HPP↔station relation подтверждена, но 2024+ observations отсутствуют; role={role}."
                ),
                entity_ids=base_ids, evidence_ids=relation_ids,
                decision="ANSWER" if has_period else "ABSTAIN",
                requirements=["temporal_overlap", "station_role"],
                metadata={"station_entity_id": station_id, "river_entity_id": river_id,
                          "period_start": start, "period_end": end, "station_role": role},
                stores=("dwh", "provenance"),
            ))
            result.append(item(
                task_type="HYDROLOGY_GENERATION_ALIGNMENT",
                fact_id=f"xdomain:alignment:{hpp_id}:{station_id}",
                query=(f"Можно ли сопоставить hydrology station «{station['station_name']}» с generation "
                       f"HPP «{hpp_name}» без временного downscaling?"),
                answer=(
                    f"Да, но только на нативном generation resolution {', '.join(generation['resolutions'])} "
                    f"за {generation['period_start_year']}–{generation['period_end_year']}; hydrology window "
                    f"{start}–{end}. Daily/monthly generation не выводится."
                    if generation and has_period else
                    "Нет: для корректного temporal alignment недостаточно generation или hydrology evidence; "
                    "отсутствующие значения нельзя считать нулём."
                ),
                entity_ids=base_ids,
                evidence_ids=[*relation_ids, *(generation.get("asset_ids") or [])] if generation else relation_ids,
                decision="ANSWER" if generation and has_period else "ABSTAIN",
                requirements=["native_temporal_resolution", "no_generation_downscaling"],
                metadata={"station_entity_id": station_id, "river_entity_id": river_id,
                          "generation_period": ([generation["period_start_year"], generation["period_end_year"]]
                                                if generation else None)},
                stores=("dwh", "provenance"),
            ))
            result.append(item(
                task_type="CROSS_STORE_HPP_HYDROLOGY",
                fact_id=f"xdomain:chain:{hpp_id}:{station_id}",
                query=(f"Обоснуй evidence chain HPP «{hpp_name}» → river → station "
                       f"«{station['station_name']}»."),
                answer=(
                    f"HPP и station связаны через одну source-backed canonical river «{station['river_name']}». "
                    f"Station role={role}; identity не выводилась из proximity или fuzzy name."
                ),
                entity_ids=base_ids, evidence_ids=relation_ids, decision="ANSWER",
                requirements=["cross_store", "no_proximity_identity"],
                metadata={"station_entity_id": station_id, "river_entity_id": river_id,
                          "station_role": role},
                stores=("dwh", "graphdb", "provenance"),
            ))
    return result


def association_items(
    training_entities: set[str], association_path: Path
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    global ASSOCIATION_ARTIFACT
    with engine().connect() as connection:
        rows = [dict(row) for row in connection.execute(text("""
            SELECT hpp_entity_id,hpp_name,station_entity_id,station_name,
                   parameter_id,parameter_name,unit,generation_unit,
                   paired_quarter_count,pearson_correlation,period_start,period_end,interpretation
            FROM vw_hpp_hydrology_quarterly_association
            ORDER BY hpp_entity_id,station_entity_id,parameter_id
        """)).mappings()]
        provenance_rows = [dict(row) for row in connection.execute(text("""
            SELECT o.entity_id, p.asset_id, p.source_id, min(p.evidence_id) AS evidence_id
            FROM fact_observation o
            JOIN fact_provenance p USING (canonical_fact_id)
            WHERE o.observation_date >= DATE '2024-01-01'
              AND p.asset_id IS NOT NULL
            GROUP BY o.entity_id, p.asset_id, p.source_id
        """)).mappings()]
    rows = [row for row in rows if str(row["hpp_entity_id"]) in training_entities]
    serializable = [{key: (value.isoformat() if hasattr(value, "isoformat") else value)
                     for key, value in row.items()} for row in rows]
    association_path.parent.mkdir(parents=True, exist_ok=True)
    association_path.write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ASSOCIATION_ARTIFACT = association_path
    assets_by_entity: dict[str, set[str]] = {}
    for row in provenance_rows:
        asset_id = str(row.get("asset_id") or "")
        if asset_id in SOURCE_ASSETS:
            assets_by_entity.setdefault(str(row["entity_id"]), set()).add(asset_id)
    result = []
    for row in rows:
        hpp_id, station_id = str(row["hpp_entity_id"]), str(row["station_entity_id"])
        fact_id = f"association:{hpp_id}:{station_id}:{row['parameter_id']}"
        paired = int(row["paired_quarter_count"] or 0)
        coefficient = row.get("pearson_correlation")
        sufficient = paired >= 2 and coefficient is not None
        answer = (
            f"Для {row['hpp_name']} и station {row['station_name']} parameter={row['parameter_name']} "
            f"paired_quarters={paired}, Pearson={float(coefficient):.6g}, period="
            f"{row['period_start']}–{row['period_end']}. {row['interpretation']}."
            if sufficient else
            f"Для {row['hpp_name']} и station {row['station_name']} parameter={row['parameter_name']} "
            f"paired_quarters={paired}; коэффициент не интерпретируется из-за недостаточного overlap. "
            f"Отсутствующие quarters не считаются нулём. {row['interpretation']}."
        )
        result.append(item(
            task_type="LAGGED_ASSOCIATION", fact_id=fact_id,
            query=(f"Оцени quarterly association generation HPP «{row['hpp_name']}» и "
                   f"{row['parameter_name']} station «{row['station_name']}» без causal claim."),
            answer=answer, entity_ids=[hpp_id, station_id],
            evidence_ids=[fact_id, *sorted(assets_by_entity.get(hpp_id, set())),
                          *sorted(assets_by_entity.get(station_id, set()))],
            decision="ANSWER" if sufficient else "ABSTAIN",
            requirements=["coverage_sufficiency", "association_not_causation"],
            metadata={"station_entity_id": station_id, "parameter_id": row["parameter_id"],
                      "paired_quarter_count": paired},
            stores=("dwh", "provenance"),
        ))
    return result, serializable


def split_components(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    parent: dict[str, str] = {}

    def find(value: str) -> str:
        parent.setdefault(value, value)
        if parent[value] != value:
            parent[value] = find(parent[value])
        return parent[value]

    def union(left: str, right: str) -> None:
        left, right = find(left), find(right)
        if left != right:
            low, high = sorted((left, right))
            parent[high] = low

    owner: dict[str, str] = {}
    for row in rows:
        entities = {str(value) for value in row.get("resolved_entities") or [] if value}
        metadata = row.get("metadata") or {}
        entities.add(str(metadata.get("entity_id") or ""))
        entities.discard("")
        anchor = min(entities)
        for entity_id in entities:
            union(anchor, entity_id)
        document_ids = list(metadata.get("document_ids") or [])
        asset = str(metadata.get("asset_id") or "")
        if asset not in {"", "artifact", "unknown", "canonical-registry"}:
            document_ids.append(asset)
        for document_id in document_ids:
            previous = owner.setdefault(str(document_id), anchor)
            union(anchor, previous)

    split_rows = {"train": [], "validation": [], "test": []}
    for row in rows:
        entity_id = str((row.get("metadata") or {}).get("entity_id"))
        bucket = int(hashlib.sha256(find(entity_id).encode()).hexdigest()[:8], 16) % 100
        split = "train" if bucket < 90 else "validation" if bucket < 95 else "test"
        split_rows[split].append(row)
    return split_rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    load_lineage()
    base_manifest = json.loads((BASE / "manifest.json").read_text(encoding="utf-8"))
    closure = json.loads(CLOSURE.read_text(encoding="utf-8"))
    rows = []
    for split in ("train", "validation", "test"):
        rows.extend(normalize_frozen_artifact(row) for row in read_jsonl(BASE / f"{split}.jsonl"))
    benchmark = json.loads(BENCHMARK_MANIFEST.read_text(encoding="utf-8"))
    training_entities = set(benchmark["training_only_entity_ids"])
    args.output.mkdir(parents=True, exist_ok=True)
    lineage_path = args.output / "source_asset_lineage.json"
    lineage_payload = json.loads(RELATION_LINEAGE.read_text(encoding="utf-8"))
    lineage_path.write_text(
        json.dumps(lineage_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    association_path = args.output / "frozen_association_rows.json"
    association_additions, association_rows = association_items(training_entities, association_path)
    additions = cross_domain_items(closure) + association_additions
    fact_ids = {str(row["metadata"]["fact_id"]) for row in rows}
    rows.extend(row for row in additions if str(row["metadata"]["fact_id"]) not in fact_ids)
    evaluation_entities = set()
    closure_by_hpp = {str(row["hpp_entity_id"]): row for row in closure.get("records") or []}
    for row in closure.get("records") or []:
        hpp_id = str(row["hpp_entity_id"])
        if hpp_id in training_entities:
            continue
        evaluation_entities.add(hpp_id)
        evaluation_entities.update(str(item["entity_id"]) for item in row.get("river_relations") or [])
        evaluation_entities.update(str(item["entity_id"]) for item in row.get("reservoir_relations") or [])
        evaluation_entities.update(str(item["station_entity_id"]) for item in row.get("relevant_stations") or [])

    def references_evaluation_entity(row: dict[str, Any]) -> bool:
        referenced = {str(value) for value in row.get("resolved_entities") or []}
        metadata = row.get("metadata") or {}
        referenced.add(str(metadata.get("entity_id") or ""))
        for key in ("station_entity_id", "river_entity_id"):
            if metadata.get(key):
                referenced.add(str(metadata[key]))
        return bool(referenced & evaluation_entities)

    before_holdout = len(rows)
    rows = [row for row in rows if not references_evaluation_entity(row)]
    splits = split_components(rows)
    files = {}
    for split, values in splits.items():
        values.sort(key=lambda row: str(row["metadata"]["fact_id"]))
        path = args.output / f"{split}.jsonl"
        path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                                for row in values), encoding="utf-8")
        files[split] = {
            "path": path.relative_to(ROOT).as_posix(),
            "examples": len(values),
            "sha256": sha(path),
        }
    manifest = {
        "schema": "ai-energy-grounded-sft/v1", "version": "v0.2.1",
        "snapshot_id": SNAPSHOT_ID,
        "derivation": "frozen v0.2 SFT plus deterministic renderings of frozen HPP closure evidence",
        "base_manifest": (BASE / "manifest.json").relative_to(ROOT).as_posix(),
        "base_manifest_sha256": sha(BASE / "manifest.json"),
        "hpp_closure_sha256": sha(CLOSURE),
        "source_asset_lineage": {
            "path": lineage_path.relative_to(ROOT).as_posix(),
            "sha256": sha(lineage_path),
            "entries": len(lineage_payload.get("entries") or {}),
        },
        "scope": "Ile-Balkhash Basin", "temporal_window": ["2024-01-01", "2026-09-28"],
        "format": "chat-completions JSONL", "split_policy": (
            "connected components across all resolved entities and source documents; deterministic 90/5/5"
        ),
        "examples": len(rows),
        "added_cross_domain_examples": sum(row["task_type"] in {
            "HPP_RIVER_RESOLUTION", "HPP_RESERVOIR_RESOLUTION", "HPP_STATION_SELECTION",
            "TEMPORAL_OVERLAP", "HYDROLOGY_GENERATION_ALIGNMENT", "CROSS_STORE_HPP_HYDROLOGY",
            "LAGGED_ASSOCIATION",
        } for row in rows),
        "removed_for_benchmark_entity_holdout": before_holdout - len(rows),
        "benchmark_manifest": BENCHMARK_MANIFEST.relative_to(ROOT).as_posix(),
        "benchmark_manifest_sha256": sha(BENCHMARK_MANIFEST),
        "evaluation_holdout_entities": len(evaluation_entities), "files": files,
        "frozen_association_rows": {
            "path": association_path.relative_to(ROOT).as_posix(),
            "rows": len(association_rows), "sha256": sha(association_path),
        },
        "task_types": dict(sorted(Counter(row["task_type"] for row in rows).items())),
        "synthetic_facts": 0, "hidden_reasoning": False,
    }
    manifest_path = args.output / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"manifest": manifest_path.as_posix(), "sha256": sha(manifest_path),
                      "examples": len(rows), "added": manifest["added_cross_domain_examples"],
                      "splits": {key: len(value) for key, value in splits.items()}}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
