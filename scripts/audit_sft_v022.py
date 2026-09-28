"""Hard-gate audit for SFT v0.2.2 before any training."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

from transformers import AutoTokenizer


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.qlora_data import training_sequence  # noqa: E402
from research.v022_response_contract import parse_response  # noqa: E402

DATA = ROOT / "research/datasets/sft-v0.2.2"
DEV = ROOT / "research/benchmarks/v0.2.1/system_bench_dev.jsonl"
OUT = ROOT / "research/training/v0.2.2"


def load(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def percentile(values: list[int], q: float) -> int:
    ordered = sorted(values)
    return ordered[round((len(ordered) - 1) * q)]


def normalize(text: str) -> str:
    text = text.casefold()
    text = re.sub(r"(?:ent|asset|ev|assert|fact|rel|alias|wqs)_[0-9a-f]+", "<id>", text)
    text = re.sub(r"\b\d+(?:[.,]\d+)?\b", "<n>", text)
    return re.sub(r"\s+", " ", text).strip()


def ids(rows: list[dict[str, Any]], field: str) -> set[str]:
    return {value for row in rows for value in row["lineage"].get(field, [])}


def main() -> int:
    train, validation, dev = load(DATA / "train.jsonl"), load(DATA / "validation.jsonl"), load(DEV)
    tokenizer = AutoTokenizer.from_pretrained(
        "Qwen/Qwen3-8B", revision="b968826d9c46dd6066d109eabc6255188de91218",
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    schema_errors, lineage_errors, sequence_lengths, input_lengths, target_lengths = [], [], [], [], []
    for split, rows in (("train", train), ("validation", validation)):
        for row in rows:
            try:
                parsed = parse_response(row["messages"][-1]["content"])
                if parsed != row["response"]:
                    schema_errors.append(f"{split}:{row['example_id']}:response_mismatch")
            except (ValueError, json.JSONDecodeError) as exc:
                schema_errors.append(f"{split}:{row['example_id']}:{exc}")
            lineage = row.get("lineage") or {}
            artifact_ok = any(item.get("path") and item.get("sha256") for item in lineage.get("immutable_artifacts") or [])
            if not lineage.get("evidence_ids") or not (lineage.get("source_asset_ids") or artifact_ok):
                lineage_errors.append(f"{split}:{row['example_id']}")
            sequence = training_sequence(tokenizer, row["messages"])
            target = sum(value != -100 for value in sequence["labels"])
            sequence_lengths.append(len(sequence["input_ids"]))
            input_lengths.append(len(sequence["input_ids"]) - target)
            target_lengths.append(target)

    train_payloads = [json.dumps(row["messages"], ensure_ascii=False, sort_keys=True) for row in train]
    normalized_payloads = [normalize(value) for value in train_payloads]
    answers = [row["response"]["answer"] for row in train]
    nonempty_answers = [answer for answer in answers if answer.strip()]
    answer_counts = Counter(normalize(answer) for answer in nonempty_answers)
    answer_prefixes = Counter(normalize(answer)[:72] for answer in nonempty_answers)
    train_entities, val_entities = ids(train, "canonical_entity_ids"), ids(validation, "canonical_entity_ids")
    train_assets, val_assets = ids(train, "source_asset_ids"), ids(validation, "source_asset_ids")
    train_evidence, val_evidence = ids(train, "evidence_ids"), ids(validation, "evidence_ids")
    train_base = {row["lineage"]["base_example_sha256"] for row in train}
    val_base = {row["lineage"]["base_example_sha256"] for row in validation}
    dev_entities = set()
    for task in dev:
        expected = task.get("expected") or {}
        for key, value in expected.items():
            if key.endswith("_entity_ids"):
                dev_entities.update(map(str, value or []))
        group = task.get("group") or {}
        dev_entities.update(str(value) for key, value in group.items() if key.endswith("_entity_id") and value)
    leakage = {
        "train_validation_entity_overlap": len(train_entities & val_entities),
        "train_validation_source_asset_overlap": len(train_assets & val_assets),
        "train_validation_evidence_overlap": len(train_evidence & val_evidence),
        "train_validation_base_derivation_overlap": len(train_base & val_base),
        "train_dev_entity_overlap": len(train_entities & dev_entities),
    }
    source_counts = Counter(value for row in train for value in row["lineage"].get("source_registry_entries", []))
    source_counts["IMMUTABLE_SNAPSHOT_ARTIFACT"] += sum(
        row["lineage"]["lineage_mode"] == "IMMUTABLE_SNAPSHOT_ARTIFACT" for row in train
    )
    gates = {
        "schema_compatibility": len(schema_errors) == 0,
        "lineage_resolved": len(lineage_errors) == 0,
        "target_truncation": sum(value > 192 for value in target_lengths) == 0,
        "sequence_truncation": sum(value > 512 for value in sequence_lengths) == 0,
        "leakage": not any(leakage.values()),
        "exact_example_duplicates": len(train_payloads) == len(set(train_payloads)),
        "dominant_answer_template": answer_counts.most_common(1)[0][1] / len(nonempty_answers) <= 0.05,
        "dominant_answer_prefix": answer_prefixes.most_common(1)[0][1] / len(nonempty_answers) <= 0.05,
    }
    report = {
        "schema": "ai-energy-sft-dataset-audit/v2", "created_at": datetime.now(timezone.utc).isoformat(),
        "version": "v0.2.2", "status": "PASS" if all(gates.values()) else "FAIL",
        "dataset": {"train": len(train), "validation": len(validation),
                    "train_sha256": sha(DATA / "train.jsonl"),
                    "validation_sha256": sha(DATA / "validation.jsonl")},
        "distribution": {
            "behavior": dict(sorted(Counter(row["behavior_class"] for row in train).items())),
            "decision": dict(sorted(Counter(row["response"]["decision"] for row in train).items())),
            "task_family": dict(sorted(Counter(row["task_family"] for row in train).items())),
            "domain": dict(sorted(Counter(row["domain"] for row in train).items())),
            "source": dict(sorted(source_counts.items())),
            "unique_entities": len(train_entities), "unique_source_assets": len(train_assets),
            "unique_evidence_ids": len(train_evidence),
        },
        "lengths": {
            "sequence": {key: percentile(sequence_lengths, q) for key, q in
                         (("p50", .5), ("p75", .75), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1))},
            "input": {key: percentile(input_lengths, q) for key, q in
                      (("p50", .5), ("p75", .75), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1))},
            "target": {key: percentile(target_lengths, q) for key, q in
                       (("p50", .5), ("p75", .75), ("p90", .9), ("p95", .95), ("p99", .99), ("max", 1))},
            "sequence_over_512": sum(value > 512 for value in sequence_lengths),
            "target_over_192": sum(value > 192 for value in target_lengths),
        },
        "duplicates": {
            "exact_example_duplicate_rows": len(train_payloads) - len(set(train_payloads)),
            "normalized_example_duplicate_rows": len(normalized_payloads) - len(set(normalized_payloads)),
            "normalized_example_duplicate_rate": (len(normalized_payloads) - len(set(normalized_payloads))) / len(train),
            "unique_normalized_answers": len(answer_counts),
            "empty_answers": len(answers) - len(nonempty_answers),
            "empty_answer_ratio": (len(answers) - len(nonempty_answers)) / len(answers),
            "dominant_answer": {"text": answer_counts.most_common(1)[0][0],
                                "count": answer_counts.most_common(1)[0][1],
                                "ratio": answer_counts.most_common(1)[0][1] / len(nonempty_answers)},
            "dominant_answer_prefix": {"prefix": answer_prefixes.most_common(1)[0][0],
                                       "count": answer_prefixes.most_common(1)[0][1],
                                       "ratio": answer_prefixes.most_common(1)[0][1] / len(nonempty_answers)},
            "top_answers": [{"answer": value, "count": count, "ratio": count / len(train)}
                            for value, count in answer_counts.most_common(20)],
        },
        "compatibility": {"schema_errors": len(schema_errors), "lineage_errors": len(lineage_errors),
                          "production_parser": "research.v022_response_contract.parse_response",
                          "evaluator_parser_test": "research/test_v022_response_contract.py"},
        "leakage": leakage, "gates": gates,
        "hard_gate_pass": all(gates.values()),
        "validation_note": "40 examples retained from the pre-existing leakage-safe validation component; not expanded with DEV or shared entities/assets.",
        "sample_targets": [row["messages"][-1]["content"] for row in train[:8]],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "dataset_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = ["# SFT v0.2.2 dataset audit", "", f"Status: **{report['status']}**", "",
             f"Train: {len(train)}; validation: {len(validation)}.", "", "## Hard gates", ""]
    lines += [f"- {key}: {'PASS' if value else 'FAIL'}" for key, value in gates.items()]
    lines += ["", "## Leakage", "", "```json", json.dumps(leakage, indent=2), "```", "",
              "## Lengths", "", "```json", json.dumps(report["lengths"], indent=2), "```", "",
              "## Template concentration", "", "```json",
              json.dumps(report["duplicates"], ensure_ascii=False, indent=2), "```", ""]
    (OUT / "dataset_audit.md").write_text("\n".join(lines), encoding="utf-8")
    with (OUT / "task_distribution.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle); writer.writerow(["task_family", "count"])
        writer.writerows(sorted(Counter(row["task_family"] for row in train).items()))
    print(json.dumps({"status": report["status"], "dataset": report["dataset"], "gates": gates,
                      "lengths": report["lengths"], "leakage": leakage,
                      "dominant_answer": report["duplicates"]["dominant_answer"]}, ensure_ascii=False, indent=2))
    return 0 if report["hard_gate_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
