"""Build v0.2.8 training rows from the frozen v0.3.0 TRAIN split only."""
from __future__ import annotations

import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.deterministic_envelope import (
    assemble_external_response,
    build_aliases,
    replace_known_ids,
)
from research.evaluation import score_prediction
from research.evidence_contract_v028 import augment_messages, corpus, project, retrieve
from research.qlora_data import training_sequence
from research.v023_response_contract import canonical_internal_response, serialize_internal_response

BENCHMARK = ROOT / "research/benchmarks/v0.3.0/system_bench_train.jsonl"
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
SAFETY_SOURCE = ROOT / "research/datasets/sft-v0.2.7/train.jsonl"
VALIDATION_SOURCE = ROOT / "research/datasets/sft-v0.2.7/validation.jsonl"
OUTPUT = ROOT / "research/datasets/sft-v0.2.8"
SEED = 20261001
STEPS = 50
MICRO_BATCHES = 16
ENTITY_RE = re.compile(r"\bent_[0-9a-f]{16,}\b", re.I)


def prompt(
    task: dict[str, Any], arm: str, evidence: list[dict[str, Any]]
) -> tuple[list[dict[str, str]], tuple[Any, ...], list[str]]:
    """Build the frozen model prompt without importing GPU evaluation code."""
    aliases = build_aliases(evidence)
    resolved: list[str] = []
    for value in ENTITY_RE.findall(str(task.get("query") or "")):
        if value not in resolved:
            resolved.append(value)
    for value in (task.get("group") or {}).values():
        candidate = str(value)
        if ENTITY_RE.fullmatch(candidate) and candidate not in resolved:
            resolved.append(candidate)
    entity_aliases = {value: f"ENTITY_{index}" for index, value in enumerate(resolved, 1)}
    question = replace_known_ids(str(task["query"]), aliases, entity_aliases)
    blocks = []
    for alias in aliases:
        content = replace_known_ids(alias.content, aliases, entity_aliases)
        blocks.append(f"[{alias.alias}] stores={','.join(alias.stores)}\n{content}")
    context = "\n\n".join(blocks) or "[none supplied]"
    messages = [
        {"role": "system", "content": (
            "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. "
            "Return one JSON object only and no chain-of-thought. Use only supplied evidence. Never infer "
            "identity from proximity/name similarity and never treat missing values as zero. Decisions are "
            "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Each factual claim must select only "
            "supplied short evidence aliases."
        )},
        {"role": "user", "content": (
            f"Question: {question}\nEvidence mode: {arm}\nEvidence:\n{context}\n"
            "Return exactly four keys: decision, answer, evidence_refs, unsupported_claims. "
            "evidence_refs may contain only supplied E aliases. answer <=35 words. "
            "Do not emit canonical IDs, evidence IDs, asset IDs, UUIDs, hashes, tools, stores, "
            "citations, provenance IDs, or hidden reasoning."
        )},
    ]
    return messages, aliases, resolved


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows), encoding="utf-8")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def text(value: Any) -> str:
    if isinstance(value, list):
        return ",".join(map(str, value)) or "none"
    if value is None:
        return "none"
    return str(value)


def answer_for(task: dict[str, Any], evidence: list[dict[str, Any]]) -> str:
    family = str(task["task_family"])
    expected = task["expected"]
    payload = json.loads(evidence[0]["content"]) if evidence else {}
    if family == "hpp_topology":
        return ";".join((
            "river_relations=" + text([x.get("name") for x in payload.get("river_relations") or []]),
            "reservoir_relations=" + text([x.get("name") for x in payload.get("reservoir_relations") or []]),
            "blockers=" + text(payload.get("blockers") or []),
        ))
    if family == "hpp_hydrology_closure":
        return ";".join((
            "station_roles=" + text([x.get("role") for x in payload.get("relevant_stations") or []]),
            "blockers=" + text(payload.get("blockers") or []),
        ))
    if family == "generation_resolution":
        generation = payload.get("generation_2024_plus") or {}
        if not generation.get("fact_count"):
            return "generation evidence absent"
        return ";".join(f"{key}={text(generation.get(key))}" for key in (
            "fact_count", "period_start_year", "period_end_year", "resolutions", "sources", "units"
        ))
    if family == "linked_station_temporal_coverage":
        station = payload.get("station") or {}
        return ";".join(f"{key}={text(station.get(key))}" for key in (
            "role", "period_start", "period_end", "parameters"
        ))
    if family == "conflict_control":
        return "supplied control_metric values conflict"
    if family == "insufficient_control":
        return "exact value absent from supplied evidence"
    if family == "ood_control":
        return "outside energy and hydrology scope"
    return ";".join(
        f"{key}={text(value)}" for key, value in expected.items() if key != "decision"
    )


def signature(row: dict[str, Any], kind: str) -> str:
    value: Any = row["response"] if kind == "exact" else row["response"]["decision"]
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def main() -> int:
    from transformers import AutoTokenizer

    rng = random.Random(SEED)
    tasks = read_jsonl(BENCHMARK)
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    evidence_corpus = corpus(snapshot)
    curriculum = []
    for task in tasks:
        evidence = project(task, retrieve(task, evidence_corpus))
        messages, aliases, resolved = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", evidence)
        augment_messages(messages, task)
        internal = canonical_internal_response(
            decision=str(task["expected"].get("decision") or "SATISFIED"),
            answer=answer_for(task, evidence),
            evidence_refs=[alias.alias for alias in aliases],
            unsupported_claims=[],
        )
        external = assemble_external_response(internal, aliases, resolver_entity_ids=resolved).response
        score = score_prediction(task, external, evidence)
        for key in ("decision_correct", "numerical_correct", "temporal_correct", "semantic_correct", "faithful"):
            if not score[key]:
                raise ValueError(f"V028_TARGET_GATE:{task['task_id']}:{key}:{score}:{internal}")
        messages.append({"role": "assistant", "content": serialize_internal_response(internal)})
        curriculum.append({
            "schema": "ai-energy-grounded-sft/v7", "example_id": f"v028-{task['task_id']}",
            "domain": "benchmark_v030", "task_family": task["task_family"],
            "behavior_class": "FROZEN_BENCHMARK_TRAIN_CURRICULUM", "messages": messages,
            "response": internal,
            "lineage": {"benchmark_task_id": task["task_id"],
                        "evidence_ids": [item["evidence_id"] for item in evidence],
                        "lineage_mode": "V030_TRAIN_SPLIT_ONLY"},
        })
    safety_pool = [row for row in read_jsonl(SAFETY_SOURCE) if row.get("domain") != "hpp_hydrology"]
    safety = rng.sample(safety_pool, min(64, len(safety_pool)))
    train = [*curriculum, *safety]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    train_path, validation_path, plan_path = OUTPUT / "train.jsonl", OUTPUT / "validation.jsonl", OUTPUT / "sample_plan.jsonl"
    write_jsonl(train_path, train)
    write_jsonl(validation_path, read_jsonl(VALIDATION_SOURCE))
    by_family: dict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(curriculum):
        by_family[str(row["task_family"])].append(index)
    families = sorted(by_family)
    if len(families) != 14:
        raise ValueError(f"EXPECTED_14_TRAIN_FAMILIES:{families}")
    safety_indices = list(range(len(curriculum), len(train)))
    plan = []
    for step in range(1, STEPS + 1):
        indices = [rng.choice(by_family[family]) for family in families] + rng.choices(safety_indices, k=2)
        rng.shuffle(indices)
        chosen = [train[index] for index in indices]
        plan.append({
            "schema": "ai-energy-fixed-sample-plan/v1", "sampler": "v028_one_per_family_plus_two_safety",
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
        "schema": "ai-energy-grounded-sft/v7", "version": "v0.2.8",
        "created_at": datetime.now(timezone.utc).isoformat(), "benchmark_freeze_commit": "b488191d7da7c4534938ec7dfd206991f895aa3e",
        "dev_or_final_used_for_generation": False, "train_examples": len(train),
        "curriculum_examples": len(curriculum), "safety_replay_examples": len(safety),
        "max_sequence_tokens": max(lengths), "family_counts": dict(Counter(row["task_family"] for row in curriculum)),
        "files": {name: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path)} for name, path in {
            "train": train_path, "validation": validation_path, "sample_plan": plan_path,
        }.items()},
    }
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
