"""Create a controlled v0.2.4 plan: identical steps 1-75, intensive semantic tail 76-100."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "research/datasets/sft-v0.2.4/train.jsonl"
SOURCE_PLAN = ROOT / "research/datasets/sft-v0.2.4/sample_plan.jsonl"
OUTPUT = ROOT / "research/datasets/sft-v0.2.4/sample_plan_intensive_tail.jsonl"
SEED = 20261001


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def signatures(row: dict[str, Any]) -> tuple[str, str, str]:
    response = row["response"]
    exact = hashlib.sha256(json.dumps(response, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    normalized = hashlib.sha256(str(response.get("decision")).encode()).hexdigest()
    structural = hashlib.sha256(
        json.dumps({"decision": response.get("decision"), "refs": len(response.get("evidence_refs") or [])}, sort_keys=True).encode()
    ).hexdigest()
    return exact, normalized, structural


def main() -> int:
    rows = read_jsonl(DATASET)
    source = read_jsonl(SOURCE_PLAN)
    result = source[:75]
    rng = random.Random(SEED)
    targeted = [i for i, row in enumerate(rows) if str(row["example_id"]).startswith("v024-benchmark-train-")]
    targeted_set = set(targeted)
    existing_hpp = [i for i, row in enumerate(rows) if row.get("domain") == "hpp_hydrology" and i not in targeted_set]
    hpp_set = set(existing_hpp)
    other = [i for i in range(len(rows)) if i not in targeted_set and i not in hpp_set]
    for step in range(76, 101):
        indices = rng.choices(targeted, k=8) + rng.choices(existing_hpp, k=3) + rng.choices(other, k=5)
        rng.shuffle(indices)
        selected = [rows[index] for index in indices]
        exact, normalized, structural = zip(*(signatures(row) for row in selected))
        result.append({
            "schema": "ai-energy-fixed-sample-plan/v1",
            "sampler": "v024_capped_semantic_balanced_intensive_tail",
            "optimizer_step": step,
            "micro_sample_start": (step - 1) * 16,
            "micro_sample_end_exclusive": step * 16,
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
    # load_fixed_sample_plan requires one sampler name for the full trajectory.
    for row in result:
        row["sampler"] = "v024_identical_1_75_intensive_targeted_76_100"
    OUTPUT.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in result), encoding="utf-8")
    print(json.dumps({
        "path": OUTPUT.relative_to(ROOT).as_posix(),
        "steps": len(result),
        "prefix_1_75_indices_identical": all(
            result[index]["dataset_indices"] == source[index]["dataset_indices"] for index in range(75)
        ),
        "tail_quota": {"targeted": 8, "existing_hpp": 3, "other": 5},
        "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
