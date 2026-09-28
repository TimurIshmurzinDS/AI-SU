"""Audit frozen training dataset and benchmark leakage before model training."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "research/datasets/sft-v0.2.1"
BENCHMARK = ROOT / "research/benchmarks/v0.2.1"
OUTPUT = ROOT / "research/experiments/v0.2.1"
BRONZE_MANIFESTS = ROOT / "AI-For-Energy-parser/storage/bronze/manifests"
CANONICAL_ENTITIES = ROOT / "AI-For-Energy-parser/storage/canonical/entities.jsonl"
PLACEHOLDERS = {"", "artifact", "unknown", "canonical-registry"}
REQUIRED = {
    "ENTITY_RESOLUTION", "ALIAS_RESOLUTION", "NUMERIC_RETRIEVAL",
    "TEMPORAL_RETRIEVAL", "TIME_SERIES_SUMMARY", "HYDROPOST_ANALYSIS",
    "HPP_CAPACITY", "HPP_GENERATION", "HPP_RELATION", "HPP_RIVER_RESOLUTION",
    "HPP_RESERVOIR_RESOLUTION", "HPP_STATION_SELECTION",
    "HYDROLOGY_GENERATION_ALIGNMENT", "TEMPORAL_OVERLAP", "LAGGED_ASSOCIATION",
    "CROSS_STORE_HPP_HYDROLOGY", "WATER_QUALITY", "RIVER_TOPOLOGY", "SPATIAL",
    "EARTH_OBSERVATION", "PROVENANCE", "CONFLICT", "PARTIAL_EVIDENCE",
    "MISSING_EVIDENCE", "OUT_OF_SCOPE", "ABSTENTION",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def documents(row: dict[str, Any]) -> set[str]:
    metadata = row.get("metadata") or {}
    result = {str(value) for value in metadata.get("document_ids") or [] if value}
    asset = str(metadata.get("asset_id") or "")
    if asset not in PLACEHOLDERS:
        result.add(asset)
    return result


def entities(row: dict[str, Any]) -> set[str]:
    metadata = row.get("metadata") or {}
    result = {str(value) for value in row.get("resolved_entities") or [] if value}
    for key in ("entity_id", "station_entity_id", "river_entity_id"):
        if metadata.get(key):
            result.add(str(metadata[key]))
    return result


def template(query: str) -> str:
    query = re.sub(r"ent_[0-9a-f]+", "<ENTITY>", query.casefold())
    query = re.sub(r"[«\"].*?[»\"]", "<NAME>", query)
    query = re.sub(r"\b\d+(?:[.,]\d+)?\b", "<NUM>", query)
    return re.sub(r"\s+", " ", query).strip()


def benchmark_entities(task: dict[str, Any]) -> set[str]:
    group, expected = task.get("group") or {}, task.get("expected") or {}
    result = set()
    for key in ("facility", "station", "river", "reservoir", "entity"):
        value = str(group.get(key) or "")
        if value.startswith("ent_"):
            result.add(value)
    for key in ("river_entity_ids", "reservoir_entity_ids", "station_entity_ids"):
        result.update(str(value) for value in expected.get(key) or [] if str(value).startswith("ent_"))
    return result


def source_assets() -> dict[str, dict[str, Any]]:
    result = {}
    for path in BRONZE_MANIFESTS.rglob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        asset_id = str(row.get("asset_id") or "")
        if asset_id:
            result[asset_id] = row
    return result


def entity_types() -> dict[str, str]:
    return {
        str(row["entity_id"]): str(row.get("entity_type") or "unknown")
        for row in read_jsonl(CANONICAL_ENTITIES)
    }


def validate_lineage(
    rows: list[tuple[str, dict[str, Any]]], assets: dict[str, dict[str, Any]]
) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = defaultdict(list)
    for split, row in rows:
        fact_id = str((row.get("metadata") or {}).get("fact_id") or "missing-fact")
        evidence = [*(row.get("evidence_items") or []), *(row.get("provenance") or [])]
        if not evidence:
            errors["missing_evidence"].append(f"{split}:{fact_id}")
            continue
        for item in evidence:
            asset_id = str(item.get("asset_id") or "")
            artifact_path = str(item.get("artifact_path") or "")
            if asset_id and asset_id in PLACEHOLDERS:
                errors["placeholder_asset_id"].append(f"{split}:{fact_id}:{asset_id}")
            elif asset_id:
                asset = assets.get(asset_id)
                if not asset:
                    errors["unknown_source_asset"].append(f"{split}:{fact_id}:{asset_id}")
                elif item.get("source_sha256") and item["source_sha256"] != asset.get("sha256"):
                    errors["source_checksum_mismatch"].append(f"{split}:{fact_id}:{asset_id}")
            if artifact_path:
                path = Path(artifact_path)
                path = path if path.is_absolute() else ROOT / path
                if not path.is_file():
                    errors["missing_artifact"].append(f"{split}:{fact_id}:{artifact_path}")
                elif str(item.get("artifact_sha256") or "") != sha(path):
                    errors["artifact_checksum_mismatch"].append(f"{split}:{fact_id}:{artifact_path}")
            if not asset_id and not artifact_path:
                errors["unresolved_evidence"] .append(f"{split}:{fact_id}")
    return {key: sorted(set(values)) for key, values in errors.items() if values}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--benchmark", type=Path, default=BENCHMARK)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    manifest = json.loads((args.dataset / "manifest.json").read_text(encoding="utf-8"))
    assets = source_assets()
    types = entity_types()
    rows: list[tuple[str, dict[str, Any]]] = []
    for split, file_info in manifest["files"].items():
        path = Path(file_info["path"])
        if not path.is_absolute():
            path = ROOT / path
        if sha(path) != file_info["sha256"]:
            raise ValueError(f"DATASET_CHECKSUM_MISMATCH:{split}")
        rows.extend((split, row) for row in read_jsonl(path))

    entity_splits: dict[str, set[str]] = defaultdict(set)
    document_splits: dict[str, set[str]] = defaultdict(set)
    fact_splits: dict[str, set[str]] = defaultdict(set)
    question_splits: dict[str, set[str]] = defaultdict(set)
    template_splits: dict[str, set[str]] = defaultdict(set)
    series_splits: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    stats: dict[str, dict[str, Any]] = defaultdict(lambda: {
        "COUNT": 0, "TRAIN": 0, "VALIDATION": 0, "TEST": 0,
        "entities": set(), "documents": set(), "sources": set(),
    })
    distribution: dict[str, Counter[str]] = defaultdict(Counter)
    duplicate_questions = 0
    seen_questions = set()
    for split, row in rows:
        task_type = str(row.get("task_type") or "")
        metadata = row.get("metadata") or {}
        query = str((row.get("messages") or [{}, {}])[1].get("content") or "")
        fact_id = str(metadata.get("fact_id") or "")
        row_entities, row_documents = entities(row), documents(row)
        item_stats = stats[task_type]
        item_stats["COUNT"] += 1
        item_stats[split.upper()] += 1
        item_stats["entities"].update(row_entities)
        item_stats["documents"].update(row_documents)
        item_stats["sources"].add(str(metadata.get("source_id") or "unknown"))
        if query in seen_questions:
            duplicate_questions += 1
        seen_questions.add(query)
        for entity_id in row_entities:
            entity_splits[entity_id].add(split)
        for document_id in row_documents:
            document_splits[document_id].add(split)
        fact_splits[fact_id].add(split)
        question_splits[query].add(split)
        template_splits[template(query)].add(split)
        parameter_match = re.search(r"показател[ья]\s+«([^»]+)»", query.casefold())
        parameter = parameter_match.group(1) if parameter_match else str(metadata.get("parameter_id") or "unknown")
        month = str(metadata.get("observation_date") or "")[:7]
        if month:
            for entity_id in row_entities:
                series_splits[(entity_id, parameter, month)].add(split)
        distribution["task_type"][task_type] += 1
        distribution["source"][str(metadata.get("source_id") or "unknown")] += 1
        distribution["entity_type"][str(metadata.get("entity_type") or "unknown")] += 1
        distribution["entity"][str(metadata.get("entity_id") or "unknown")] += 1
        distribution["parameter"][parameter] += 1
        distribution["month_year"][month or "not_applicable"] += 1
        distribution["query_template"][template(query)] += 1
        for document_id in row_documents or {"placeholder_or_compiled"}:
            distribution["document"][document_id] += 1

    benchmark_manifest = json.loads((args.benchmark / "manifest.json").read_text(encoding="utf-8"))
    dev_tasks = read_jsonl(args.benchmark / "system_bench_dev.jsonl")
    test_tasks = read_jsonl(args.benchmark / "system_bench_test.jsonl")
    train_entities = set().union(*(entities(row) for split, row in rows if split == "train"))
    dev_entities = set().union(*(benchmark_entities(task) for task in dev_tasks))
    test_entities = set().union(*(benchmark_entities(task) for task in test_tasks))
    entity_leakage = {key: sorted(value) for key, value in entity_splits.items() if len(value) > 1}
    document_leakage = {key: sorted(value) for key, value in document_splits.items() if len(value) > 1}
    fact_leakage = {key: sorted(value) for key, value in fact_splits.items() if len(value) > 1}
    time_series_leakage = {"|".join(key): sorted(value) for key, value in series_splits.items()
                           if len(value) > 1}
    missing_tasks = sorted(REQUIRED - set(stats))
    lineage_errors = validate_lineage(rows, assets)
    typed_entity_leakage = {
        entity_type: sorted(entity_id for entity_id in entity_leakage if types.get(entity_id) == entity_type)
        for entity_type in ("hydrological_station", "hydropower_plant", "river", "reservoir")
    }
    cross_domain = {key: stats[key]["COUNT"] for key in sorted(stats) if key in {
        "HPP_RIVER_RESOLUTION", "HPP_RESERVOIR_RESOLUTION", "HPP_STATION_SELECTION",
        "HYDROLOGY_GENERATION_ALIGNMENT", "TEMPORAL_OVERLAP", "LAGGED_ASSOCIATION",
        "CROSS_STORE_HPP_HYDROLOGY",
    }}
    leakage_report = {
        "schema": "ai-energy-leakage-audit/v1",
        "dataset_manifest_sha256": sha(args.dataset / "manifest.json"),
        "benchmark_manifest_sha256": sha(args.benchmark / "manifest.json"),
        "entity_leakage_internal": entity_leakage,
        "document_leakage_internal": document_leakage,
        "fact_leakage_internal": fact_leakage,
        "time_series_leakage_internal": time_series_leakage,
        "exact_question_leakage": {key: sorted(value) for key, value in question_splits.items()
                                   if len(value) > 1},
        "template_reuse_across_splits": sum(len(value) > 1 for value in template_splits.values()),
        "template_reuse_interpretation": (
            "Template reuse alone is not evidence leakage; entity/document/fact/time-series isolation is enforced."
        ),
        "benchmark_dev_entity_overlap_with_sft_train": sorted(train_entities & dev_entities),
        "benchmark_test_entity_overlap_with_sft_train": sorted(train_entities & test_entities),
        "entity_leakage_by_required_type": typed_entity_leakage,
        "hpp_system_chain_policy": "all referenced HPP/river/reservoir/station entities are unioned before split",
        "lineage_errors": lineage_errors,
        "source_asset_contract": (
            "Every evidence reference resolves either to an immutable Bronze SourceAsset or to an existing "
            "checksummed derived artifact; placeholder and unknown asset IDs fail the audit."
        ),
    }
    passed = not any((entity_leakage, document_leakage, fact_leakage, time_series_leakage,
                      leakage_report["exact_question_leakage"],
                      leakage_report["benchmark_dev_entity_overlap_with_sft_train"],
                      leakage_report["benchmark_test_entity_overlap_with_sft_train"], missing_tasks,
                      duplicate_questions, lineage_errors))
    audit = {
        "schema": "ai-energy-final-dataset-audit/v1", "passed": passed,
        "snapshot_id": manifest["snapshot_id"], "dataset_version": manifest["version"],
        "dataset_manifest_sha256": sha(args.dataset / "manifest.json"),
        "benchmark_version": benchmark_manifest["version"],
        "benchmark_manifest_sha256": sha(args.benchmark / "manifest.json"),
        "examples": len(rows), "splits": dict(Counter(split for split, _ in rows)),
        "benchmark_splits": {"dev": len(dev_tasks), "test": len(test_tasks)},
        "task_table": [{
            "TASK_TYPE": key, "COUNT": value["COUNT"], "TRAIN": value["TRAIN"],
            "VALIDATION": value["VALIDATION"], "TEST": value["TEST"],
            "UNIQUE_ENTITIES": len(value["entities"]),
            "UNIQUE_DOCUMENTS": len(value["documents"]),
            "UNIQUE_SOURCES": len(value["sources"]),
        } for key, value in sorted(stats.items())],
        "missing_required_task_types": missing_tasks,
        "cross_domain_counts": cross_domain,
        "diversity": {
            "largest_task_share": max(distribution["task_type"].values()) / len(rows),
            "simple_observation_lookup_share": sum(distribution["task_type"][key] for key in (
                "NUMERIC_RETRIEVAL", "TEMPORAL_RETRIEVAL", "TIME_SERIES_SUMMARY", "HYDROPOST_ANALYSIS"
            )) / len(rows),
            "near_duplicate_exact_questions": duplicate_questions,
            "distributions": {key: dict(value.most_common()) for key, value in distribution.items()},
        },
        "lineage": {
            "bronze_source_assets_indexed": len(assets),
            "errors": lineage_errors,
            "contract": leakage_report["source_asset_contract"],
        },
        "leakage_report": "research/experiments/v0.2.1/leakage_report.json",
        "synthetic_facts": manifest.get("synthetic_facts"),
        "hidden_reasoning": manifest.get("hidden_reasoning"),
        "limitations": [],
    }
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "dataset_audit.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (args.output / "leakage_report.json").write_text(
        json.dumps(leakage_report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    with (args.output / "task_distribution.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(audit["task_table"][0]))
        writer.writeheader()
        writer.writerows(audit["task_table"])
    print(json.dumps({"passed": passed, "examples": len(rows), "splits": audit["splits"],
                      "benchmark": audit["benchmark_splits"], "missing_tasks": missing_tasks,
                      "cross_domain": cross_domain,
                      "dev_entity_overlap": len(train_entities & dev_entities),
                      "test_entity_overlap": len(train_entities & test_entities)}, ensure_ascii=False))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
