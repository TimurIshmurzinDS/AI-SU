"""Build TRAIN-only paraphrase augmentation for v0.2.9 robustness repair."""
from __future__ import annotations

import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.deterministic_envelope import assemble_external_response
from research.evaluation import score_prediction
from research.evidence_contract_v029 import augment_messages, corpus, project, retrieve
from research.v023_response_contract import canonical_internal_response, serialize_internal_response
from scripts.build_sft_v028_benchmark import answer_for, prompt

BENCHMARK = ROOT / "research/benchmarks/v0.3.0/system_bench_train.jsonl"
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
SAFETY_SOURCE = ROOT / "research/datasets/sft-v0.2.8/train.jsonl"
VALIDATION_SOURCE = ROOT / "research/datasets/sft-v0.2.8/validation.jsonl"
OUTPUT = ROOT / "research/datasets/sft-v0.2.9"
SEED = 20261001
STEPS = 20

VARIANTS = {
    "hpp_topology": (
        "Audit topology for {name}. Copy exact river names, reservoir names and every blocker; use none for an empty list.",
        "For {name}, distinguish proven topology from missing links and fill all three answer fields with values.",
        "Read the evidence for {name}: which river/reservoir relations exist and which blocker tokens remain?",
        "Return complete topology fields for {name}; never output bare field labels or infer a nearby feature.",
        "Determine relation sufficiency for {name}. Existing links may coexist with blockers, so preserve both.",
        "Using E aliases only, render river_relations, reservoir_relations and blockers for {name} without repetition.",
    ),
    "hpp_hydrology_closure": (
        "Audit hydrology closure for {name}: copy station roles and blockers, using none when a list is empty.",
        "For {name}, decide closure from relevant_stations rather than from unrelated blocker categories.",
        "Return complete station_roles and blockers values for {name}; do not emit repeated empty labels.",
        "Which exact station roles are supplied for {name}, and which exact blockers remain?",
        "If any relevant station is supplied for {name}, preserve its role and use SATISFIED while reporting blockers.",
        "Using evidence only, render station_roles and blockers for {name} once, then stop.",
    ),
    "generation_resolution": (
        "For {name}, report exact generation coverage; if it is absent, do not turn null into zero.",
        "Distinguish missing generation evidence from a measured zero for {name}, preserving native resolution.",
        "Read generation_2024_plus for {name} and copy its fields exactly, or state that generation evidence is absent.",
        "Does {name} have permitted generation facts? Never fabricate fact_count=0 for null evidence.",
        "Return the exact generation years, resolutions, sources and units for {name}, otherwise abstain cleanly.",
        "Render generation coverage for {name} once without empty repeated fields or invented numeric values.",
    ),
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def signature(row: dict[str, Any], decision_only: bool = False) -> str:
    value: Any = row["response"]["decision"] if decision_only else row["response"]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    rng = random.Random(SEED)
    tasks = read_jsonl(BENCHMARK)
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    evidence_corpus = corpus(snapshot)
    unique: dict[tuple[str, str], dict[str, Any]] = {}
    for task in tasks:
        family = str(task.get("task_family") or "")
        if family not in VARIANTS:
            continue
        facility = str((task.get("group") or {}).get("facility") or "")
        unique.setdefault((facility, family), task)

    augmented: list[dict[str, Any]] = []
    for (facility, family), source_task in sorted(unique.items()):
        projected = project(source_task, retrieve(source_task, evidence_corpus))
        payload = json.loads(projected[0]["content"])
        name = str(payload.get("hpp_name") or facility)
        for variant_index, query_template in enumerate(VARIANTS[family], 1):
            task = {**source_task, "query": query_template.format(name=name)}
            task["task_id"] = "v029-" + hashlib.sha256(
                f"{facility}|{family}|{variant_index}|{task['query']}".encode()
            ).hexdigest()[:16]
            messages, aliases, resolved = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", projected)
            augment_messages(messages, task)
            internal = canonical_internal_response(
                decision=str(task["expected"].get("decision") or "SATISFIED"),
                answer=answer_for(task, projected),
                evidence_refs=[alias.alias for alias in aliases], unsupported_claims=[],
            )
            external = assemble_external_response(internal, aliases, resolver_entity_ids=resolved).response
            score = score_prediction(task, external, projected)
            for key in ("decision_correct", "numerical_correct", "temporal_correct", "semantic_correct", "faithful"):
                if not score[key]:
                    raise ValueError(f"V029_TARGET_GATE:{task['task_id']}:{key}:{score}:{internal}")
            messages.append({"role": "assistant", "content": serialize_internal_response(internal)})
            augmented.append({
                "schema": "ai-energy-grounded-sft/v8", "example_id": task["task_id"],
                "domain": "v029_train_only_robustness", "task_family": family,
                "behavior_class": "PARAPHRASE_ROBUSTNESS_REPAIR", "messages": messages,
                "response": internal,
                "lineage": {"benchmark_task_id": source_task["task_id"], "facility": facility,
                            "evidence_ids": [item["evidence_id"] for item in projected],
                            "source_split": "v0.3.0_train", "variant_index": variant_index},
            })

    safety_pool = [row for row in read_jsonl(SAFETY_SOURCE) if row.get("domain") != "benchmark_v030"]
    safety = rng.sample(safety_pool, min(64, len(safety_pool)))
    train = [*augmented, *safety]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path = OUTPUT / "train.jsonl"
    validation_path = OUTPUT / "validation.jsonl"
    plan_path = OUTPUT / "sample_plan.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, read_jsonl(VALIDATION_SOURCE))

    pools: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(augmented):
        family = str(row["task_family"])
        decision = str(row["response"]["decision"])
        if family == "generation_resolution":
            key = "generation_absent" if decision == "INSUFFICIENT" else "generation_present"
        else:
            key = f"{family}_{'positive' if decision == 'SATISFIED' else 'negative'}"
        pools[key].append(index)
    widths = {
        "hpp_topology_negative": 4, "hpp_topology_positive": 2,
        "hpp_hydrology_closure_negative": 3, "hpp_hydrology_closure_positive": 2,
        "generation_absent": 2, "generation_present": 1,
    }
    if any(not pools[key] for key in widths):
        raise ValueError(f"V029_EMPTY_POOL:{ {key: len(pools[key]) for key in widths} }")
    safety_indices = list(range(len(augmented), len(train)))
    plan = []
    for step in range(1, STEPS + 1):
        indices: list[int] = []
        for key, width in widths.items():
            indices.extend(rng.choices(pools[key], k=width))
        indices.extend(rng.choices(safety_indices, k=2))
        rng.shuffle(indices)
        chosen = [train[index] for index in indices]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "v029_train_only_robustness",
            "optimizer_step": step, "micro_sample_start": (step - 1) * 16,
            "micro_sample_end_exclusive": step * 16, "dataset_indices": indices,
            "example_ids": [row["example_id"] for row in chosen],
            "domains": [row.get("domain") for row in chosen],
            "task_families": [row.get("task_family") for row in chosen],
            "decisions": [row["response"]["decision"] for row in chosen],
            "exact_target_signatures": [signature(row) for row in chosen],
            "normalized_target_signatures": [signature(row, True) for row in chosen],
            "structural_signatures": [signature(row, True) for row in chosen],
            "tools_patterns": [[] for _ in chosen],
        })
    write_jsonl(plan_path, plan)
    manifest = {
        "schema": "ai-energy-grounded-sft/v8", "version": "v0.2.9",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "final_benchmark_used_for_generation": False,
        "source_benchmark": "v0.3.0 TRAIN only",
        "train_examples": len(train), "augmented_examples": len(augmented),
        "safety_replay_examples": len(safety), "optimizer_steps": STEPS,
        "family_counts": dict(Counter(row["task_family"] for row in augmented)),
        "sampling_pools": {key: len(value) for key, value in pools.items()},
        "widths_per_step": widths,
        "files": {name: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path)} for name, path in {
            "train": train_path, "validation": validation_path, "sample_plan": plan_path,
        }.items()},
    }
    (OUTPUT / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
