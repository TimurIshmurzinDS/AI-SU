"""Build v0.2.7 rule curriculum and a source-ID-held-out calibration split."""
from __future__ import annotations

import copy
import hashlib
import json
import random
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research.baseline_eval import _evidence_corpus
from research.hf_finetuned_eval_v023 import prompt
from research.qlora_data import training_sequence
from research.task_contract_v027 import augment_messages
from research.v023_response_contract import canonical_internal_response, serialize_internal_response

SOURCE = ROOT / "research/datasets/sft-v0.2.5"
OUTPUT = ROOT / "research/datasets/sft-v0.2.7"
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
SEED = 20261001
STEPS = 40
MICRO_BATCHES = 16
HOLDOUT_SOURCES = ("data_egov", "kazhydromet", "hydrorivers", "geonames")
DEV_QUARANTINE = {"copernicus", "osm_eo_hydro"}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def add_contract_to_curriculum(row: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(row)
    result["example_id"] = str(result["example_id"]).replace("v025-", "v027-")
    assistant = result["messages"].pop()
    augment_messages(result["messages"], {
        "query": "",
        "group": {"task_family": result.get("task_family")},
    })
    result["messages"].append(assistant)
    result["schema"] = "ai-energy-grounded-sft/v6"
    result["behavior_class"] = "EVIDENCE_RULE_CURRICULUM_V027"
    return result


def source_task(source_id: str, payload: dict[str, Any], variant: int) -> dict[str, Any]:
    queries = (
        f"What is the measured ingestion state of source {source_id}?",
        f"Report the measured ingestion state of source {source_id}, including asset count and status.",
        f"For source {source_id}, give the exact measured ingestion state: asset_count and status.",
        f"Read source {source_id} registry evidence and return both measured asset_count and status.",
    )
    return {
        "task_id": f"v027-source-{source_id}-v{variant}",
        "category": "provenance",
        "query": queries[variant],
        "required_stores": ["source_registry", "raw_bronze"],
        "group": {"source": source_id, "task_family": "source_ingestion_state"},
        "expected": {"asset_count": payload.get("asset_count"), "status": payload.get("status")},
        "snapshot_id": "research-v0.2-9a38b76d8f5d0228",
    }


def source_training_row(task: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(source["content"])
    compact = dict(source)
    compact["content"] = json.dumps({
        "source_id": payload.get("source_id"),
        "asset_count": payload.get("asset_count"),
        "status": payload.get("status"),
    }, ensure_ascii=False, sort_keys=True)
    messages, _, _ = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", [compact])
    augment_messages(messages, task)
    internal = canonical_internal_response(
        decision="SATISFIED",
        answer=f"asset_count={payload.get('asset_count')}; status={payload.get('status')}",
        evidence_refs=["E1"], unsupported_claims=[],
    )
    messages.append({"role": "assistant", "content": serialize_internal_response(internal)})
    return {
        "schema": "ai-energy-grounded-sft/v6",
        "example_id": task["task_id"],
        "domain": "source_registry",
        "task_family": "source_ingestion_state",
        "behavior_class": "EVIDENCE_RULE_CURRICULUM_V027",
        "messages": messages,
        "response": internal,
        "lineage": {
            "source_evidence_id": source["evidence_id"],
            "lineage_mode": "DETERMINISTIC_SOURCE_REGISTRY_PROJECTION",
        },
    }


def signature(row: dict[str, Any], kind: str) -> str:
    value: Any = row["response"] if kind == "exact" else row["response"]["decision"]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    from transformers import AutoTokenizer

    rng = random.Random(SEED)
    prior = read_jsonl(SOURCE / "train.jsonl")
    hpp = [add_contract_to_curriculum(row) for row in prior if row.get("behavior_class") == "EVIDENCE_SYNTHESIS_CURRICULUM"]
    safety_pool = [row for row in prior if row.get("behavior_class") != "EVIDENCE_SYNTHESIS_CURRICULUM"]
    corpus = _evidence_corpus(json.loads(SNAPSHOT.read_text(encoding="utf-8")))
    source_map = {
        str(item["evidence_id"]).split(":", 1)[1]: item
        for item in corpus if str(item.get("evidence_id") or "").startswith("source:")
    }
    train_sources = sorted(set(source_map) - set(HOLDOUT_SOURCES) - DEV_QUARANTINE)
    source_rows = []
    for source_id in train_sources:
        payload = json.loads(source_map[source_id]["content"])
        source_rows.extend(source_training_row(source_task(source_id, payload, variant), source_map[source_id]) for variant in range(4))
    safety = rng.sample(safety_pool, min(64, len(safety_pool)))
    train = [*hpp, *source_rows, *safety]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path = OUTPUT / "train.jsonl"
    validation_path = OUTPUT / "validation.jsonl"
    plan_path = OUTPUT / "sample_plan.jsonl"
    calibration_path = OUTPUT / "heldout_source_calibration.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, read_jsonl(SOURCE / "validation.jsonl"))
    calibration = []
    for source_id in HOLDOUT_SOURCES:
        payload = json.loads(source_map[source_id]["content"])
        calibration.extend(source_task(source_id, payload, variant) for variant in range(4))
    write_jsonl(calibration_path, calibration)

    closure = [i for i, row in enumerate(train) if row.get("task_family") == "hpp_hydrology_closure"]
    other_hpp = [i for i, row in enumerate(train) if row.get("domain") == "hpp_hydrology" and i not in closure]
    source_indices = [i for i, row in enumerate(train) if row.get("task_family") == "source_ingestion_state"]
    safety_indices = [i for i, row in enumerate(train) if row.get("behavior_class") != "EVIDENCE_RULE_CURRICULUM_V027"]
    plan = []
    for step in range(1, STEPS + 1):
        indices = (rng.choices(closure, k=6) + rng.choices(other_hpp, k=4)
                   + rng.choices(source_indices, k=4) + rng.choices(safety_indices, k=2))
        rng.shuffle(indices)
        chosen = [train[index] for index in indices]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "v027_rules_6closure_4hpp_4source_2safety",
            "optimizer_step": step, "micro_sample_start": (step - 1) * MICRO_BATCHES,
            "micro_sample_end_exclusive": step * MICRO_BATCHES, "dataset_indices": indices,
            "example_ids": [row["example_id"] for row in chosen], "domains": [row.get("domain") for row in chosen],
            "task_families": [row.get("task_family") for row in chosen],
            "decisions": [row["response"]["decision"] for row in chosen],
            "exact_target_signatures": [signature(row, "exact") for row in chosen],
            "normalized_target_signatures": [signature(row, "normalized") for row in chosen],
            "structural_signatures": [signature(row, "normalized") for row in chosen],
            "tools_patterns": [[] for _ in chosen],
        })
    write_jsonl(plan_path, plan)
    tokenizer = AutoTokenizer.from_pretrained(
        "Qwen/Qwen3-8B", revision="b968826d9c46dd6066d109eabc6255188de91218",
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    lengths = [len(training_sequence(tokenizer, row["messages"])["input_ids"]) for row in train]
    manifest = {
        "schema": "ai-energy-grounded-sft/v6", "version": "v0.2.7",
        "created_at": datetime.now(timezone.utc).isoformat(), "dev_used_for_generation": False,
        "dev_failure_categories_used_for_rule_design": ["DECISION_STATE_RULE", "SOURCE_FIELD_OMISSION"],
        "final_test_used": False, "train_examples": len(train), "hpp_examples": len(hpp),
        "source_examples": len(source_rows), "safety_replay_examples": len(safety),
        "heldout_source_ids": list(HOLDOUT_SOURCES), "dev_quarantined_source_ids": sorted(DEV_QUARANTINE),
        "train_source_ids": train_sources, "heldout_calibration_tasks": len(calibration),
        "max_sequence_tokens": max(lengths), "family_counts": dict(Counter(row.get("task_family") for row in train)),
        "files": {name: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path)} for name, path in {
            "train": train_path, "validation": validation_path, "sample_plan": plan_path,
            "heldout_source_calibration": calibration_path,
        }.items()},
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
