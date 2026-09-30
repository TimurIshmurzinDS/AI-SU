"""Build a compact, source-backed semantic curriculum for HPP evidence synthesis."""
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

from backend.agent_hub.deterministic_envelope import assemble_external_response
from research.baseline_eval import _evidence_corpus, _structured_retrieval
from research.evaluation import score_prediction
from research.hf_finetuned_eval_v023 import prompt, resolver_ids
from research.qlora_data import training_sequence
from research.v023_response_contract import canonical_internal_response, serialize_internal_response
from scripts.build_sft_v024 import compact_answer

SOURCE = ROOT / "research/datasets/sft-v0.2.4"
OUTPUT = ROOT / "research/datasets/sft-v0.2.5"
BENCHMARK_MANIFEST = ROOT / "research/benchmarks/v0.2.1/manifest.json"
PARENT_TASKS = ROOT / "research/snapshots/v0.2/system_bench.jsonl"
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
SEED = 20261001
VARIANTS = 4
STEPS = 20
MICRO_BATCHES = 16


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compact_evidence(task: dict[str, Any], source: dict[str, Any]) -> dict[str, Any]:
    payload = json.loads(source["content"])
    expected = task.get("expected") or {}
    family = (task.get("group") or {}).get("task_family")
    result: dict[str, Any] = {"hpp_name": payload.get("hpp_name")}
    if family == "linked_station_temporal_coverage":
        station_id = (task.get("group") or {}).get("station")
        station = next(item for item in payload.get("relevant_stations") or [] if item.get("station_entity_id") == station_id)
        result.update({
            "station_name": station.get("station_name"), "role": station.get("role"),
            "role_evidence": station.get("role_evidence"),
            "observation_count_2024_plus": station.get("observation_count_2024_plus"),
            "parameters": station.get("parameters") or [], "period_start": station.get("period_start"),
            "period_end": station.get("period_end"),
            "evidence_decision": "SATISFIED" if station.get("observation_count_2024_plus") else "INSUFFICIENT",
        })
        for key in ("role", "parameters", "period_start", "period_end"):
            if result[key] != expected.get(key):
                raise ValueError(f"COMPACT_EVIDENCE_MISMATCH:{task['task_id']}:{key}")
    elif family == "generation_resolution":
        generation = payload.get("generation_2024_plus") or {}
        result["generation_2024_plus"] = {
            key: generation.get(key) for key in (
                "fact_count", "period_start_year", "period_end_year", "resolutions", "units", "sources"
            )
        }
        for key, value in result["generation_2024_plus"].items():
            if value != (expected.get("generation") or {}).get(key):
                raise ValueError(f"COMPACT_EVIDENCE_MISMATCH:{task['task_id']}:{key}")
    elif family == "hpp_topology":
        result.update({
            "river_relations": [{"name": item.get("name")} for item in payload.get("river_relations") or []],
            "reservoir_relations": [{"name": item.get("name")} for item in payload.get("reservoir_relations") or []],
            "blockers": payload.get("blockers") or [], "closure_status": payload.get("closure_status"),
        })
        if result["blockers"] != (expected.get("blockers") or []):
            raise ValueError(f"COMPACT_EVIDENCE_MISMATCH:{task['task_id']}:blockers")
    elif family == "hpp_hydrology_closure":
        result.update({
            "relevant_stations": [
                {"station_name": item.get("station_name"), "role": item.get("role")}
                for item in payload.get("relevant_stations") or []
            ],
            "blockers": payload.get("blockers") or [], "closure_status": payload.get("closure_status"),
        })
        roles = [item["role"] for item in result["relevant_stations"]]
        if roles != (expected.get("station_roles") or []) or result["blockers"] != (expected.get("blockers") or []):
            raise ValueError(f"COMPACT_EVIDENCE_MISMATCH:{task['task_id']}:closure")
    else:
        raise ValueError(f"UNSUPPORTED_FAMILY:{family}")
    return {
        "evidence_id": source["evidence_id"],
        "stores": list(task.get("required_stores") or source.get("stores") or []),
        "canonical_entity_ids": list({*resolver_ids(task), *[
            str(value) for key in ("river_entity_ids", "reservoir_entity_ids", "station_entity_ids")
            for value in expected.get(key) or []
        ]}),
        "source_asset_id": source.get("source_asset_id"),
        "content": json.dumps(result, ensure_ascii=False, sort_keys=True),
    }


def query_variant(query: str, variant: int) -> str:
    if variant == 0:
        return query
    prefixes = (
        "Using only the supplied evidence, preserve every literal role, blocker, date, parameter and resolution required by this question: ",
        "Give a compact evidence-backed answer; do not omit categorical status tokens: ",
        "Read the matching entity record, not another record in the bundle, and answer: ",
    )
    return prefixes[variant - 1] + query


def make_row(task: dict[str, Any], evidence: dict[str, Any], variant: int) -> dict[str, Any]:
    current = dict(task)
    current["query"] = query_variant(str(task["query"]), variant)
    messages, aliases, resolved = prompt(current, "E_QLORA_EVIDENCE_PIPELINE", [evidence])
    internal = canonical_internal_response(
        decision=str((task.get("expected") or {}).get("decision") or "SATISFIED"),
        answer=compact_answer(task), evidence_refs=["E1"], unsupported_claims=[],
    )
    external = assemble_external_response(internal, aliases, resolver_entity_ids=resolved).response
    score = score_prediction(task, external, [evidence])
    for key in ("decision_correct", "numerical_correct", "temporal_correct", "semantic_correct", "faithful"):
        if not score[key]:
            raise ValueError(f"CURRICULUM_TARGET_GATE:{task['task_id']}:{variant}:{key}:{score}")
    messages.append({"role": "assistant", "content": serialize_internal_response(internal)})
    return {
        "schema": "ai-energy-grounded-sft/v5",
        "example_id": f"v025-curriculum-{task['task_id']}-v{variant}",
        "domain": "hpp_hydrology", "task_family": (task.get("group") or {}).get("task_family"),
        "behavior_class": "EVIDENCE_SYNTHESIS_CURRICULUM", "messages": messages, "response": internal,
        "lineage": {
            "benchmark_task_id": task["task_id"], "compact_source_evidence_id": evidence["evidence_id"],
            "canonical_entity_ids": resolver_ids(task), "evidence_ids": [evidence["evidence_id"]],
            "source_asset_ids": [evidence["source_asset_id"]] if evidence.get("source_asset_id") else [],
            "lineage_mode": "DETERMINISTIC_COMPACTION_OF_TRAINING_ONLY_EVIDENCE",
        },
        "deterministic_envelope": {"resolver_entity_ids": resolved, "expected_external_response": external, "frozen_score": score},
    }


def signature(row: dict[str, Any], kind: str) -> str:
    if kind == "exact":
        value: Any = row["response"]
    elif kind == "normalized":
        value = row["response"]["decision"]
    else:
        value = {"decision": row["response"]["decision"], "refs": len(row["response"].get("evidence_refs") or [])}
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    from transformers import AutoTokenizer

    benchmark = json.loads(BENCHMARK_MANIFEST.read_text(encoding="utf-8"))
    training_ids = set(benchmark["removed_task_ids"])
    all_tasks = read_jsonl(PARENT_TASKS)
    calibration_ids = {row["task_id"] for row in read_jsonl(SOURCE / "targeted_calibration.jsonl")}
    tasks = [row for row in all_tasks if row["task_id"] in training_ids - calibration_ids]
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)
    curriculum = []
    for task in tasks:
        retrieved = _structured_retrieval(task, corpus)
        if len(retrieved) != 1:
            raise ValueError(f"EXPECTED_ONE_EVIDENCE_ITEM:{task['task_id']}:{len(retrieved)}")
        evidence = compact_evidence(task, retrieved[0])
        curriculum.extend(make_row(task, evidence, variant) for variant in range(VARIANTS))
    base = read_jsonl(SOURCE / "train.jsonl")
    rng = random.Random(SEED)
    safety_pool = [row for row in base if not str(row["example_id"]).startswith("v024-")]
    safety = rng.sample(safety_pool, len(curriculum))
    train = [*curriculum, *safety]
    validation = read_jsonl(SOURCE / "validation.jsonl")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path, validation_path, plan_path = OUTPUT / "train.jsonl", OUTPUT / "validation.jsonl", OUTPUT / "sample_plan.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, validation)
    curriculum_indices = list(range(len(curriculum)))
    safety_indices = list(range(len(curriculum), len(train)))
    plan = []
    for step in range(1, STEPS + 1):
        indices = rng.choices(curriculum_indices, k=12) + rng.choices(safety_indices, k=4)
        rng.shuffle(indices)
        chosen = [train[index] for index in indices]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "v025_curriculum_12_semantic_4_safety",
            "optimizer_step": step, "micro_sample_start": (step - 1) * MICRO_BATCHES,
            "micro_sample_end_exclusive": step * MICRO_BATCHES, "dataset_indices": indices,
            "example_ids": [row["example_id"] for row in chosen], "domains": [row.get("domain") for row in chosen],
            "task_families": [row.get("task_family") for row in chosen],
            "decisions": [row["response"]["decision"] for row in chosen],
            "exact_target_signatures": [signature(row, "exact") for row in chosen],
            "normalized_target_signatures": [signature(row, "normalized") for row in chosen],
            "structural_signatures": [signature(row, "structural") for row in chosen],
            "tools_patterns": [sorted((row.get("deterministic_envelope") or {}).get("expected_external_response", {}).get("tools") or []) for row in chosen],
        })
    write_jsonl(plan_path, plan)
    tokenizer = AutoTokenizer.from_pretrained(
        "Qwen/Qwen3-8B", revision="b968826d9c46dd6066d109eabc6255188de91218",
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    lengths = [len(training_sequence(tokenizer, row["messages"])["input_ids"]) for row in train]
    manifest = {
        "schema": "ai-energy-grounded-sft/v5", "version": "v0.2.5",
        "created_at": datetime.now(timezone.utc).isoformat(), "dev_used_for_generation": False,
        "final_test_used": False, "curriculum_tasks": len(tasks), "curriculum_examples": len(curriculum),
        "safety_replay_examples": len(safety), "train_examples": len(train),
        "max_sequence_tokens": max(lengths),
        "family_counts": dict(sorted(Counter(row["task_family"] for row in curriculum).items())),
        "files": {
            "train": {"path": train_path.relative_to(ROOT).as_posix(), "sha256": sha(train_path)},
            "validation": {"path": validation_path.relative_to(ROOT).as_posix(), "sha256": sha(validation_path)},
            "sample_plan": {"path": plan_path.relative_to(ROOT).as_posix(), "sha256": sha(plan_path)},
        },
    }
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
