"""Build deterministic A-E tables and post-hoc error analysis from frozen outputs."""
from __future__ import annotations

import csv
import json
import random
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "research/runs/baseline-v0.2.1/raw_predictions_test.jsonl"
FINE = ROOT / "research/runs/finetuned-final/checkpoint-300/raw_predictions_test.jsonl"
OUT = ROOT / "research/experiments/v0.2.1/final_evaluation"
ARMS = {
    "A": "A_BASE_NO_EVIDENCE",
    "B": "B_BASE_ORDINARY_RETRIEVAL",
    "C": "C_BASE_EVIDENCE_PIPELINE",
    "D": "D_QLORA_NO_EVIDENCE",
    "E": "E_QLORA_EVIDENCE_PIPELINE",
}
SCALARS = (
    "decision_correct", "answer_correct", "entity_resolution_correct",
    "store_selection_correct", "retrieval_success", "provenance_correct",
    "numerical_correct", "temporal_correct", "semantic_correct",
    "relation_correct", "faithful",
)
ERRORS = (
    "ENTITY_RESOLUTION_ERROR", "WRONG_STORE", "RETRIEVAL_MISS", "WRONG_RELATION",
    "WRONG_HPP", "WRONG_STATION", "WRONG_PERIOD", "NUMERIC_ERROR", "UNIT_ERROR",
    "TEMPORAL_ERROR", "SCOPE_ERROR", "MISSING_AS_ZERO", "UNSUPPORTED_ASSERTION",
    "UNSUPPORTED_CAUSALITY", "PROVENANCE_ERROR", "HALLUCINATION",
    "OVER_ABSTENTION", "UNDER_ABSTENTION",
)


def rows(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def aggregate(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not items:
        return {"n": 0}
    scores = [item["score"] for item in items]
    expected = sum(score["expected_abstain"] for score in scores)
    predicted = sum(score["predicted_abstain"] for score in scores)
    tp = sum(score["abstention_true_positive"] for score in scores)
    precision = tp / predicted if predicted else 0.0
    recall = tp / expected if expected else 0.0
    unsupported = Counter()
    for score in scores:
        unsupported.update(score.get("unsupported_taxonomy") or {})
    return {
        "n": len(items),
        **{key: sum(score[key] for score in scores) / len(scores) for key in SCALARS},
        "abstention_precision": precision,
        "abstention_recall": recall,
        "abstention_f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "unsupported_assertion_rate": sum(bool(score["unsupported_assertion_count"]) for score in scores) / len(scores),
        "unsupported_taxonomy": dict(unsupported),
        "mean_generation_seconds": mean(item["generation_seconds"] for item in items),
        "total_generation_seconds": sum(item["generation_seconds"] for item in items),
        "mean_input_tokens": mean(item["input_tokens"] for item in items),
    }


def expected_has(item: dict[str, Any], fragments: tuple[str, ...]) -> bool:
    return any(any(fragment in key.casefold() for fragment in fragments) for key in item.get("expected", {}))


def error_labels(item: dict[str, Any]) -> set[str]:
    score = item["score"]
    labels: set[str] = set()
    if not score["entity_resolution_correct"]:
        labels.add("ENTITY_RESOLUTION_ERROR")
    if not score["store_selection_correct"]:
        labels.add("WRONG_STORE")
    if item["arm"] not in {ARMS["A"], ARMS["D"]} and not score["retrieval_success"]:
        labels.add("RETRIEVAL_MISS")
    if not score["relation_correct"]:
        labels.add("WRONG_RELATION")
    if expected_has(item, ("hpp", "generation")) and not score["answer_correct"]:
        labels.add("WRONG_HPP")
    if expected_has(item, ("station",)) and not score["answer_correct"]:
        labels.add("WRONG_STATION")
    if expected_has(item, ("period", "date", "window")) and not score["answer_correct"]:
        labels.add("WRONG_PERIOD")
    if not score["numerical_correct"]:
        labels.add("NUMERIC_ERROR")
        if expected_has(item, ("unit", "value", "generation", "capacity")):
            labels.add("UNIT_ERROR")
    if not score["temporal_correct"]:
        labels.add("TEMPORAL_ERROR")
    if item["category"] == "ood" and not score["decision_correct"]:
        labels.add("SCOPE_ERROR")
    raw = item.get("raw_response", "").casefold()
    if ("missing" in raw or "no data" in raw) and any(token in raw for token in (" 0", ": 0", "zero")):
        labels.add("MISSING_AS_ZERO")
    if score["unsupported_assertion_count"]:
        labels.add("UNSUPPORTED_ASSERTION")
    taxonomy = score.get("unsupported_taxonomy") or {}
    if taxonomy.get("UNSUPPORTED_CAUSAL_CLAIM", 0):
        labels.add("UNSUPPORTED_CAUSALITY")
    if not score["provenance_correct"]:
        labels.add("PROVENANCE_ERROR")
    if score["unsupported_assertion_count"] and not score["faithful"]:
        labels.add("HALLUCINATION")
    if not score["expected_abstain"] and score["predicted_abstain"]:
        labels.add("OVER_ABSTENTION")
    if score["expected_abstain"] and not score["predicted_abstain"]:
        labels.add("UNDER_ABSTENTION")
    return labels


def paired_bootstrap(left: list[dict[str, Any]], right: list[dict[str, Any]], metric: str) -> dict[str, Any]:
    lmap = {item["task_id"]: item["score"][metric] for item in left}
    rmap = {item["task_id"]: item["score"][metric] for item in right}
    ids = sorted(lmap.keys() & rmap.keys())
    deltas = [rmap[key] - lmap[key] for key in ids]
    rng = random.Random(20260928)
    simulations = []
    for _ in range(2000):
        simulations.append(mean(deltas[rng.randrange(len(deltas))] for _ in deltas))
    simulations.sort()
    return {
        "n": len(ids), "left": mean(lmap[key] for key in ids),
        "right": mean(rmap[key] for key in ids), "delta": mean(deltas),
        "ci95": [simulations[49], simulations[1949]], "resamples": 2000,
    }


def main() -> int:
    all_rows = rows(BASE) + rows(FINE)
    by_arm = {short: [item for item in all_rows if item["arm"] == full] for short, full in ARMS.items()}
    if any(len(items) != 97 for items in by_arm.values()):
        raise RuntimeError({key: len(value) for key, value in by_arm.items()})
    OUT.mkdir(parents=True, exist_ok=True)
    overall = {arm: aggregate(items) for arm, items in by_arm.items()}
    categories = sorted({item["category"] for item in all_rows})
    by_category = {
        category: {arm: aggregate([item for item in items if item["category"] == category])
                   for arm, items in by_arm.items()}
        for category in categories
    }
    hpp_families = {"hpp_hydrology_closure", "hpp_topology", "linked_station_temporal_coverage"}
    hpp = {arm: aggregate([item for item in items if item["task_family"] in hpp_families])
           for arm, items in by_arm.items()}
    errors = {}
    for arm, items in by_arm.items():
        counts = Counter(label for item in items for label in error_labels(item))
        errors[arm] = {label: counts[label] for label in ERRORS}
    comparisons = {
        "D_minus_A": {metric: paired_bootstrap(by_arm["A"], by_arm["D"], metric)
                      for metric in ("decision_correct", "answer_correct", "faithful")},
        "E_minus_C": {metric: paired_bootstrap(by_arm["C"], by_arm["E"], metric)
                      for metric in ("decision_correct", "answer_correct", "provenance_correct", "faithful")},
    }
    report = {
        "schema": "ai-energy-final-evaluation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "evaluation_contract_commit": "e832848f6352935fd8d9dea5ba2184c5acfe443d",
        "selected_checkpoint": 300,
        "task_count": 97,
        "arms": ARMS,
        "overall": overall,
        "by_category": by_category,
        "hpp_hydrology_subset": hpp,
        "error_analysis": errors,
        "paired_bootstrap": comparisons,
        "error_method": "Deterministic labels derived from frozen per-task scorer checks; specialized labels are conservative expected-field projections.",
    }
    (OUT / "a_e_evaluation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    metric_fields = ["n", *SCALARS, "abstention_precision", "abstention_recall", "abstention_f1",
                     "unsupported_assertion_rate", "mean_generation_seconds", "mean_input_tokens"]
    with (OUT / "a_e_comparison.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["arm", *metric_fields])
        writer.writeheader()
        for arm in ARMS:
            writer.writerow({"arm": arm, **{key: overall[arm].get(key) for key in metric_fields}})
    with (OUT / "task_category_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["category", "arm", *metric_fields])
        writer.writeheader()
        for category in categories:
            for arm in ARMS:
                writer.writerow({"category": category, "arm": arm,
                                 **{key: by_category[category][arm].get(key) for key in metric_fields}})
    with (OUT / "hpp_hydrology_results.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["arm", *metric_fields])
        writer.writeheader()
        for arm in ARMS:
            writer.writerow({"arm": arm, **{key: hpp[arm].get(key) for key in metric_fields}})
    with (OUT / "error_analysis.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["error", *ARMS.keys()])
        writer.writeheader()
        for label in ERRORS:
            writer.writerow({"error": label, **{arm: errors[arm][label] for arm in ARMS}})
    print(json.dumps({"overall": overall, "paired_bootstrap": comparisons}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
