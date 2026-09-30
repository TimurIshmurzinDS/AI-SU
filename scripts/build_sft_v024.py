"""Build leakage-controlled v0.2.4 evidence-reading repair data and sample plan.

The added tasks are exclusively the benchmark rows declared training-only in
v0.2.1.  Kapshagay is held out as targeted calibration; FINAL TEST and frozen
DEV are neither read nor used by this builder.
"""
from __future__ import annotations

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

from backend.agent_hub.deterministic_envelope import assemble_external_response, build_aliases
from research.baseline_eval import _evidence_corpus, _structured_retrieval
from research.evaluation import bound_evidence, score_prediction
from research.hf_finetuned_eval_v023 import prompt, resolver_ids
from research.qlora_data import training_sequence
from research.v023_response_contract import canonical_internal_response, serialize_internal_response

SOURCE = ROOT / "research/datasets/sft-v0.2.3"
OUTPUT = ROOT / "research/datasets/sft-v0.2.4"
BENCHMARK_MANIFEST = ROOT / "research/benchmarks/v0.2.1/manifest.json"
PARENT_BENCHMARK = ROOT / "research/snapshots/v0.2/system_bench.jsonl"
SNAPSHOT_MANIFEST = ROOT / "research/snapshots/v0.2/manifest.json"
CALIBRATION_FACILITY = "ent_5aeca723ccda530c987931dc336464fd"  # Kapshagay
SEED = 20260930
OPTIMIZER_STEPS = 300
MICRO_BATCHES_PER_STEP = 16


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_answer(task: dict[str, Any]) -> str:
    expected = task.get("expected") or {}
    family = (task.get("group") or {}).get("task_family")
    if family in {"hpp_hydrology_closure", "hpp_topology"}:
        parts = []
        blockers = expected.get("blockers") or []
        roles = list(dict.fromkeys(expected.get("station_roles") or []))
        if blockers:
            parts.append("blockers=" + ",".join(map(str, blockers)))
        if roles:
            parts.append("station_roles=" + ",".join(map(str, roles)))
        if not parts:
            parts.append("source-backed topology and linked stations are available")
        return "; ".join(parts) + "."
    if family == "linked_station_temporal_coverage":
        parts = [f"role={expected.get('role')}"]
        if expected.get("period_start") and expected.get("period_end"):
            parts.append(f"period={expected['period_start']}..{expected['period_end']}")
        parameters = expected.get("parameters") or []
        parts.append("parameters=" + (",".join(map(str, parameters)) if parameters else "none"))
        return "; ".join(parts) + "."
    if family == "generation_resolution":
        generation = expected.get("generation") or {}
        return (
            f"facts={generation.get('fact_count')}; period={generation.get('period_start_year')}.."
            f"{generation.get('period_end_year')}; resolutions={','.join(generation.get('resolutions') or [])}; "
            f"sources={','.join(generation.get('sources') or [])}; units={','.join(generation.get('units') or [])}."
        )
    raise ValueError(f"UNSUPPORTED_TARGETED_FAMILY:{family}")


def targeted_row(task: dict[str, Any], evidence: list[dict[str, Any]], tokenizer: Any) -> dict[str, Any]:
    bounded = bound_evidence(evidence, tokenizer, 1400)
    messages, aliases, resolved = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", bounded)
    answer = compact_answer(task)
    internal = canonical_internal_response(
        decision=str((task.get("expected") or {}).get("decision") or "SATISFIED"),
        answer=answer,
        evidence_refs=[alias.alias for alias in aliases[:5]],
        unsupported_claims=[],
    )
    external = assemble_external_response(internal, aliases, resolver_entity_ids=resolved).response
    score = score_prediction(task, external, bounded)
    if not score["decision_correct"] or not score["numerical_correct"] or not score["temporal_correct"] or not score["semantic_correct"]:
        raise ValueError(f"TARGET_DOES_NOT_SATISFY_FROZEN_SCORER:{task['task_id']}:{score}")
    messages.append({"role": "assistant", "content": serialize_internal_response(internal)})
    return {
        "schema": "ai-energy-grounded-sft/v4",
        "example_id": f"v024-benchmark-train-{task['task_id']}",
        "domain": "hpp_hydrology",
        "task_family": (task.get("group") or {}).get("task_family"),
        "behavior_class": "EVIDENCE_SYNTHESIS",
        "phrasing_origin": "TRAINING_ONLY_BENCHMARK_STYLE",
        "generation_rule": "v0.2.4-training-only-benchmark-evidence-repair",
        "messages": messages,
        "response": internal,
        "lineage": {
            "snapshot_id": json.loads(SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))["snapshot_id"],
            "benchmark_task_id": task["task_id"],
            "canonical_entity_ids": resolver_ids(task),
            "evidence_ids": [item["evidence_id"] for item in bounded],
            "source_asset_ids": [item["source_asset_id"] for item in bounded if item.get("source_asset_id")],
            "lineage_mode": "V021_DECLARED_TRAINING_ONLY_TASK",
        },
        "deterministic_envelope": {
            "resolver_entity_ids": resolved,
            "expected_external_response": external,
            "frozen_score": score,
        },
    }


def signatures(row: dict[str, Any]) -> tuple[str, str, str]:
    response = row["response"]
    exact = hashlib.sha256(json.dumps(response, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    normalized = hashlib.sha256(str(response.get("decision")).encode()).hexdigest()
    structural = hashlib.sha256(
        json.dumps({"decision": response.get("decision"), "refs": len(response.get("evidence_refs") or [])}, sort_keys=True).encode()
    ).hexdigest()
    return exact, normalized, structural


def make_sample_plan(rows: list[dict[str, Any]], path: Path) -> list[dict[str, Any]]:
    rng = random.Random(SEED)
    targeted = [i for i, row in enumerate(rows) if str(row["example_id"]).startswith("v024-benchmark-train-")]
    existing_hpp = [i for i, row in enumerate(rows) if row.get("domain") == "hpp_hydrology" and i not in targeted]
    other = [i for i in range(len(rows)) if i not in set(targeted) and i not in set(existing_hpp)]
    if not targeted or not existing_hpp or not other:
        raise ValueError("EMPTY_SAMPLE_BUCKET")
    result = []
    for step in range(1, OPTIMIZER_STEPS + 1):
        indices = rng.choices(targeted, k=2) + rng.choices(existing_hpp, k=3) + rng.choices(other, k=11)
        rng.shuffle(indices)
        selected = [rows[index] for index in indices]
        exact, normalized, structural = zip(*(signatures(row) for row in selected))
        result.append({
            "schema": "ai-energy-fixed-sample-plan/v1",
            "sampler": "v024_capped_semantic_balanced_2_targeted_3_hpp_11_other",
            "optimizer_step": step,
            "micro_sample_start": (step - 1) * MICRO_BATCHES_PER_STEP,
            "micro_sample_end_exclusive": step * MICRO_BATCHES_PER_STEP,
            "dataset_indices": indices,
            "example_ids": [row["example_id"] for row in selected],
            "domains": [row.get("domain") for row in selected],
            "task_families": [row.get("task_family") for row in selected],
            "decisions": [row["response"]["decision"] for row in selected],
            "exact_target_signatures": list(exact),
            "normalized_target_signatures": list(normalized),
            "structural_signatures": list(structural),
            "tools_patterns": [sorted((row.get("deterministic_envelope") or {}).get("expected_external_response", {}).get("tools") or []) for row in selected],
        })
    write_jsonl(path, result)
    return result


def main() -> int:
    from transformers import AutoTokenizer

    manifest = json.loads(BENCHMARK_MANIFEST.read_text(encoding="utf-8"))
    removed_ids = set(manifest["removed_task_ids"])
    parent = {row["task_id"]: row for row in read_jsonl(PARENT_BENCHMARK)}
    tasks = [parent[task_id] for task_id in manifest["removed_task_ids"]]
    if {task["task_id"] for task in tasks} != removed_ids:
        raise ValueError("TRAINING_ONLY_TASK_SET_MISMATCH")
    calibration = [task for task in tasks if (task.get("group") or {}).get("facility") == CALIBRATION_FACILITY]
    train_tasks = [task for task in tasks if task not in calibration]
    if not calibration or not train_tasks:
        raise ValueError("INVALID_TARGETED_SPLIT")
    tokenizer = AutoTokenizer.from_pretrained(
        "Qwen/Qwen3-8B", revision="b968826d9c46dd6066d109eabc6255188de91218",
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    snapshot = json.loads(SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)
    additions = [targeted_row(task, _structured_retrieval(task, corpus), tokenizer) for task in train_tasks]
    base_train = read_jsonl(SOURCE / "train.jsonl")
    validation = read_jsonl(SOURCE / "validation.jsonl")
    train = [*base_train, *additions]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path, validation_path = OUTPUT / "train.jsonl", OUTPUT / "validation.jsonl"
    calibration_path, plan_path = OUTPUT / "targeted_calibration.jsonl", OUTPUT / "sample_plan.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, validation)
    write_jsonl(calibration_path, calibration)
    plan = make_sample_plan(train, plan_path)
    lengths = [len(training_sequence(tokenizer, row["messages"])["input_ids"]) for row in train]
    payload = {
        "schema": "ai-energy-grounded-sft/v4",
        "version": "v0.2.4",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_dataset": SOURCE.relative_to(ROOT).as_posix(),
        "benchmark_contract": BENCHMARK_MANIFEST.relative_to(ROOT).as_posix(),
        "dev_used_for_generation": False,
        "final_test_used": False,
        "training_only_tasks_total": len(tasks),
        "targeted_train_tasks": len(train_tasks),
        "targeted_calibration_tasks": len(calibration),
        "targeted_calibration_facility": CALIBRATION_FACILITY,
        "train_examples": len(train),
        "validation_examples": len(validation),
        "max_sequence_tokens": max(lengths),
        "sample_plan": {
            "optimizer_steps": len(plan), "micro_batches_per_step": MICRO_BATCHES_PER_STEP,
            "sha256": sha(plan_path),
            "per_step_quota": {"targeted": 2, "existing_hpp": 3, "other": 11},
        },
        "targeted_family_counts": dict(sorted(Counter((task.get("group") or {}).get("task_family") for task in train_tasks).items())),
        "files": {
            "train": {"path": train_path.relative_to(ROOT).as_posix(), "sha256": sha(train_path)},
            "validation": {"path": validation_path.relative_to(ROOT).as_posix(), "sha256": sha(validation_path)},
            "targeted_calibration": {"path": calibration_path.relative_to(ROOT).as_posix(), "sha256": sha(calibration_path)},
            "sample_plan": {"path": plan_path.relative_to(ROOT).as_posix(), "sha256": sha(plan_path)},
        },
    }
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
