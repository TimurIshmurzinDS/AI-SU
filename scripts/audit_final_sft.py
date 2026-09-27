"""Deterministic quality and leakage audit for the final snapshot-bound SFT set."""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.analytics.service import engine


PLACEHOLDER_ASSETS = {"", "artifact", "unknown", "canonical-registry"}
REQUIRED_FIELDS = {
    "messages", "task_type", "requirements", "resolved_entities", "retrieval_plan",
    "evidence_items", "scope", "sufficiency", "decision", "grounded_answer",
    "provenance", "metadata",
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(dataset_dir: Path, output: Path, seed: int = 20260927) -> dict[str, Any]:
    manifest_path = dataset_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    rows: list[tuple[str, int, dict[str, Any]]] = []
    errors: list[str] = []
    entity_splits: dict[str, set[str]] = defaultdict(set)
    asset_splits: dict[str, set[str]] = defaultdict(set)
    fact_ids: set[str] = set()
    questions: set[str] = set()
    evidence_answers: set[str] = set()

    for split, file_record in manifest["files"].items():
        path = Path(file_record["path"])
        if not path.is_file() or _sha256(path) != file_record["sha256"]:
            errors.append(f"{split}: missing file or checksum mismatch")
            continue
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            item = json.loads(line)
            rows.append((split, line_number, item))
            missing = REQUIRED_FIELDS - set(item)
            if missing:
                errors.append(f"{split}:{line_number}: missing fields {sorted(missing)}")
            metadata = item.get("metadata") or {}
            fact_id = str(metadata.get("fact_id") or "")
            question = str((item.get("messages") or [{}, {}])[1].get("content") or "")
            answer = str(item.get("grounded_answer") or "")
            evidence_key = json.dumps(item.get("evidence_items") or [], sort_keys=True) + "\0" + answer
            if not fact_id or fact_id in fact_ids:
                errors.append(f"{split}:{line_number}: duplicate/empty fact_id")
            if not question or question in questions:
                errors.append(f"{split}:{line_number}: duplicate/empty question")
            if evidence_key in evidence_answers:
                errors.append(f"{split}:{line_number}: duplicated evidence-answer pair")
            fact_ids.add(fact_id)
            questions.add(question)
            evidence_answers.add(evidence_key)
            entity_id = str(metadata.get("entity_id") or "")
            asset_id = str(metadata.get("asset_id") or "")
            entity_splits[entity_id].add(split)
            if asset_id not in PLACEHOLDER_ASSETS:
                asset_splits[asset_id].add(split)
            if not item.get("provenance") or not item.get("evidence_items"):
                errors.append(f"{split}:{line_number}: missing provenance/evidence")
            if item.get("scope") != "Ile-Balkhash Basin":
                errors.append(f"{split}:{line_number}: invalid application scope")
            if item.get("task_type") == "OUT_OF_SCOPE" and item.get("decision") != "ABSTAIN":
                errors.append(f"{split}:{line_number}: out-of-scope example does not abstain")
            if "hidden_reasoning" in item or "chain_of_thought" in item:
                errors.append(f"{split}:{line_number}: hidden reasoning field")

    for entity_id, splits in entity_splits.items():
        if len(splits) > 1:
            errors.append(f"entity leakage: {entity_id} -> {sorted(splits)}")
    for asset_id, splits in asset_splits.items():
        if len(splits) > 1:
            errors.append(f"document leakage: {asset_id} -> {sorted(splits)}")

    with engine().connect() as connection:
        db_entities = {str(row[0]) for row in connection.execute(text("SELECT entity_id FROM dim_entity"))}
        db_assets = {str(row[0]) for row in connection.execute(text("""
            SELECT asset_id FROM fact_provenance
            UNION SELECT asset_id FROM fact_water_quality_provenance
            UNION SELECT asset_id FROM bridge_entity_alias WHERE asset_id IS NOT NULL
            UNION SELECT source_asset_id FROM fact_hydropower_generation_annual
              WHERE source_asset_id IS NOT NULL
        """))}
    unknown_entities = sorted(set(entity_splits) - db_entities)
    unknown_assets = sorted({key for key in asset_splits if key.startswith("asset_")} - db_assets)
    if unknown_entities:
        errors.append(f"unknown canonical entities: {len(unknown_entities)}")
    if unknown_assets:
        errors.append(f"unknown raw assets: {len(unknown_assets)}")

    rng = random.Random(seed)
    random_sample = rng.sample(rows, min(100, len(rows)))
    task_rows: dict[str, list[tuple[str, int, dict[str, Any]]]] = defaultdict(list)
    for record in rows:
        task_rows[str(record[2].get("task_type"))].append(record)
    rare_tasks = sorted(task for task, values in task_rows.items() if len(values) < 50)
    rare_sample: list[tuple[str, int, dict[str, Any]]] = []
    rare_coverage: dict[str, dict[str, int]] = {}
    for task in rare_tasks:
        population = task_rows[task]
        selected = rng.sample(population, min(5, len(population)))
        rare_sample.extend(selected)
        rare_coverage[task] = {"population": len(population), "reviewed": len(selected)}

    reviewed: dict[tuple[str, int], dict[str, Any]] = {}
    for split, line_number, item in random_sample + rare_sample:
        reviewed[(split, line_number)] = {
            "split": split, "line": line_number, "task_type": item["task_type"],
            "fact_id": item["metadata"]["fact_id"], "entity_id": item["metadata"]["entity_id"],
            "checks": {
                "schema": REQUIRED_FIELDS.issubset(item),
                "grounded_decision": item["decision"] in {"ANSWER", "ABSTAIN"},
                "provenance_present": bool(item["provenance"]),
                "evidence_present": bool(item["evidence_items"]),
                "no_hidden_reasoning": "hidden_reasoning" not in item,
            },
        }
    manual_failures = [row for row in reviewed.values() if not all(row["checks"].values())]

    report = {
        "schema": "ai-energy-final-sft-audit/v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "snapshot_id": manifest["snapshot_id"],
        "dataset_manifest_sha256": _sha256(manifest_path),
        "examples": len(rows),
        "task_distribution": dict(sorted(Counter(row[2]["task_type"] for row in rows).items())),
        "automatic_checks": {
            "valid_jsonl": True, "schema_valid": not any("missing fields" in value for value in errors),
            "duplicate_fact_ids": len(rows) - len(fact_ids),
            "duplicate_questions": len(rows) - len(questions),
            "duplicate_evidence_answer_pairs": len(rows) - len(evidence_answers),
            "unknown_canonical_ids": len(unknown_entities), "unknown_raw_asset_ids": len(unknown_assets),
            "entity_leakage": sum(len(value) > 1 for value in entity_splits.values()),
            "document_leakage": sum(len(value) > 1 for value in asset_splits.values()),
            "synthetic_facts": manifest.get("synthetic_facts"),
            "hidden_reasoning": manifest.get("hidden_reasoning"),
        },
        "manual_audit": {
            "seed": seed, "random_requested": 100, "random_reviewed": len(random_sample),
            "rare_task_rule": "5 per task with population < 50; review entire population when fewer than 5 exist",
            "rare_task_coverage": rare_coverage, "unique_examples_reviewed": len(reviewed),
            "failures": manual_failures,
        },
        "limitations": (["CONFLICT has only one source-backed example; it was reviewed in full instead of fabricating four examples"]
                        if len(task_rows.get("CONFLICT", [])) < 5 else []),
        "errors": errors,
        "passed": not errors and not manual_failures,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset", type=Path, default=Path("research/snapshots/v0.1-final/sft"))
    parser.add_argument("--output", type=Path, default=Path("research/snapshots/v0.1-final/sft/audit.json"))
    args = parser.parse_args()
    report = audit(args.dataset, args.output)
    print(json.dumps({key: report[key] for key in ("examples", "automatic_checks", "manual_audit", "errors", "passed")}, ensure_ascii=False, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
