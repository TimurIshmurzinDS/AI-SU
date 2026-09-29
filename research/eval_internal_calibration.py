"""Evaluate a candidate adapter on the internal, train-excluded calibration split.

This evaluator does not read DEV or FINAL TEST and does not alter the frozen
evaluation contract. It measures candidate-selection diagnostics only.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import sys
import time
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.hf_baseline_eval import parse_json  # noqa: E402
from research.v022_response_contract import KEYS, parse_response  # noqa: E402

DEFAULT_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
DEFAULT_SPLIT = ROOT / "research/training/v0.2.2/comparison/internal_calibration_split.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def exact_array(prediction: dict[str, Any], expected: dict[str, Any], key: str) -> bool:
    return prediction.get(key) == expected.get(key)


def normalize_text(text: str) -> str:
    text = re.sub(r"ent_[0-9a-f]{16,}", "<ENTITY_ID>", text, flags=re.I)
    text = re.sub(r"(?:asset|ev|obs)_[0-9a-f]{16,}", "<EVIDENCE_ID>", text, flags=re.I)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "<DATE>", text)
    text = re.sub(r"\b\d+(?:[.,]\d+)?\b", "<NUMBER>", text)
    return re.sub(r"\s+", " ", text).strip()


def output_signatures(row: dict[str, Any]) -> tuple[str, str]:
    raw = row["raw_response"]
    exact = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    value = row.get("strict_prediction")
    if value is None:
        normalized = normalize_text(raw)
    else:
        normalized = json.dumps({
            "decision": value["decision"],
            "answer": normalize_text(value["answer"]),
            "citations": ["<CITATION>"] * len(value["citations"]),
            "tools": value["tools"],
            "resolved_entity_ids": ["<ENTITY_ID>"] * len(value["resolved_entity_ids"]),
            "unsupported_claims": [normalize_text(item) for item in value["unsupported_claims"]],
        }, ensure_ascii=False, separators=(",", ":"))
    return exact, hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def decision_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    result = {}
    for decision in ("SATISFIED", "INSUFFICIENT", "CONFLICTING", "NOT_APPLICABLE"):
        expected_positive = sum(row["expected"]["decision"] == decision for row in rows)
        predicted_positive = sum(row["parsed_prediction"].get("decision") == decision for row in rows)
        true_positive = sum(
            row["expected"]["decision"] == decision
            and row["parsed_prediction"].get("decision") == decision
            for row in rows
        )
        result[decision] = {
            "support": expected_positive,
            "predicted": predicted_positive,
            "precision": true_positive / predicted_positive if predicted_positive else None,
            "recall": true_positive / expected_positive if expected_positive else None,
        }
    return result


def domain_group(domain: str) -> str:
    return {
        "hpp": "HPP",
        "hpp_generation": "HPP_GENERATION",
        "hpp_hydrology": "HPP_HYDROLOGY",
        "station_hydrology": "STATION_HYDROLOGY",
        "topology": "TOPOLOGY",
        "provenance": "PROVENANCE",
        "water_quality": "WATER_QUALITY",
        "earth_observation": "EO_SPATIAL",
        "spatial": "EO_SPATIAL",
        "out_of_scope": "OUT_OF_SCOPE",
    }.get(domain, "OTHER")


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(rows)
    def rate(key: str) -> float:
        return sum(bool(row[key]) for row in rows) / count if count else 0.0

    decision_counts = Counter(row["parsed_prediction"].get("decision") for row in rows)
    tools_counts = Counter(
        json.dumps(row["parsed_prediction"].get("tools"), ensure_ascii=False, separators=(",", ":"))
        for row in rows
    )
    exact_outputs = Counter(output_signatures(row)[0] for row in rows)
    normalized_outputs = Counter(output_signatures(row)[1] for row in rows)
    expected_decisions = {row["expected"]["decision"] for row in rows}
    tools_only_fragments = Counter(
        row["raw_response"] for row in rows if row["raw_is_json_array"]
    )
    unexpected_unsupported = sum(
        bool(set(row["parsed_prediction"].get("unsupported_claims") or [])
             - set(row["expected"].get("unsupported_claims") or []))
        for row in rows
    )
    return {
        "examples": count,
        "json_parse_rate": rate("json_parse_valid"),
        "six_key_complete_rate": rate("six_key_present"),
        "strict_six_key_schema_rate": rate("strict_schema_valid"),
        "raw_json_array_rate": rate("raw_is_json_array"),
        "tools_only_array_count": sum(row["raw_is_json_array"] for row in rows),
        "truncated_json_count": sum(row["truncated_json"] for row in rows),
        "empty_output_count": sum(row["empty_output"] for row in rows),
        "malformed_object_count": sum(row["malformed_object"] for row in rows),
        "empty_output_rate": rate("empty_output"),
        "reached_max_new_tokens_rate": rate("reached_max_new_tokens"),
        "decision_accuracy": rate("decision_exact"),
        "tools_exact_rate": rate("tools_exact"),
        "citations_exact_rate": rate("citations_exact"),
        "resolved_entity_ids_exact_rate": rate("resolved_entity_ids_exact"),
        "unsupported_claims_exact_rate": rate("unsupported_claims_exact"),
        "all_six_fields_exact_rate": rate("all_six_fields_exact"),
        "decision_metrics": decision_metrics(rows),
        "expected_abstention_count": sum(
            row["expected"]["decision"] == "INSUFFICIENT" for row in rows
        ),
        "predicted_abstention_count": sum(
            row["parsed_prediction"].get("decision") == "INSUFFICIENT" for row in rows
        ),
        "unexpected_unsupported_claim_example_rate": unexpected_unsupported / count if count else 0.0,
        "decision_distribution": dict(decision_counts),
        "top_decision_share": max(decision_counts.values(), default=0) / count if count else 0.0,
        "top_tools_array_share": max(tools_counts.values(), default=0) / count if count else 0.0,
        "unique_tools_arrays": len(tools_counts),
        "most_frequent_generated_exact_output_share": (
            max(exact_outputs.values(), default=0) / count if count else 0.0
        ),
        "most_frequent_generated_normalized_output_share": (
            max(normalized_outputs.values(), default=0) / count if count else 0.0
        ),
        "most_frequent_tools_only_fragment": (
            {"fragment": tools_only_fragments.most_common(1)[0][0],
             "count": tools_only_fragments.most_common(1)[0][1]}
            if tools_only_fragments else None
        ),
        "single_decision_collapse": len(decision_counts) == 1 and len(expected_decisions) > 1,
        "schema_collapse_rate": 1.0 - rate("strict_schema_valid"),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--split", type=Path, default=DEFAULT_SPLIT)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    split = json.loads(args.split.read_text(encoding="utf-8"))
    train_path = ROOT / config["dataset"]["train"]
    train_rows = read_jsonl(train_path)
    indices = split["calibration_indices"]
    tasks = [train_rows[index] for index in indices]
    expected_ids = split["calibration_example_ids"]
    if [row["example_id"] for row in tasks] != expected_ids:
        raise RuntimeError("CALIBRATION_INDEX_ID_MISMATCH")

    model_config_path = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
    model_config = json.loads(model_config_path.read_text(encoding="utf-8"))["model"]
    tokenizer = AutoTokenizer.from_pretrained(
        model_config["model_id"], revision=model_config["tokenizer_revision"],
        cache_dir=args.cache_dir, local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    quant = config["quantization"]
    base = AutoModelForCausalLM.from_pretrained(
        model_config["model_id"], revision=model_config["revision"],
        cache_dir=args.cache_dir, local_files_only=True,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type=quant["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=quant["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
        dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    )
    model = PeftModel.from_pretrained(base, args.adapter.resolve(), is_trainable=False)
    model.eval()
    args.output.mkdir(parents=True, exist_ok=True)
    raw_path = args.output / "raw_predictions_internal_calibration.jsonl"
    prior = read_jsonl(raw_path) if raw_path.is_file() else []
    completed = {row["example_id"] for row in prior}
    rows = list(prior)

    for task in tasks:
        if task["example_id"] in completed:
            continue
        messages = task["messages"][:-1]
        input_ids = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            enable_thinking=False, return_tensors="pt",
        ).to("cuda")
        if input_ids.shape[1] > int(model_config["max_input_tokens"]):
            raise RuntimeError(f"CALIBRATION_PROMPT_TOO_LONG:{task['example_id']}")
        started = time.perf_counter()
        with torch.inference_mode():
            generated = model.generate(
                input_ids=input_ids,
                attention_mask=torch.ones_like(input_ids),
                max_new_tokens=int(model_config["max_new_tokens"]),
                do_sample=False,
                pad_token_id=tokenizer.pad_token_id,
                eos_token_id=tokenizer.eos_token_id,
            )
        continuation = generated[0, input_ids.shape[1]:]
        raw = tokenizer.decode(continuation, skip_special_tokens=True).strip()
        prediction = parse_json(raw)
        expected = task["response"]
        try:
            strict = parse_response(raw)
            strict_error = None
        except (ValueError, json.JSONDecodeError) as exc:
            strict = None
            strict_error = f"{type(exc).__name__}:{exc}"
        try:
            decoded_json = json.loads(raw)
        except json.JSONDecodeError:
            decoded_json = None
        json_parse_valid = decoded_json is not None
        six_key_present = (
            isinstance(decoded_json, dict) and set(decoded_json) == set(KEYS)
        )
        field_exact = {key: prediction.get(key) == expected.get(key) for key in KEYS}
        row = {
            "example_id": task["example_id"], "domain": task["domain"],
            "task_family": task["task_family"], "behavior_class": task["behavior_class"],
            "expected": expected, "raw_response": raw, "parsed_prediction": prediction,
            "strict_prediction": strict, "strict_schema_valid": strict is not None,
            "strict_schema_error": strict_error,
            "json_parse_valid": json_parse_valid,
            "decoded_json_type": type(decoded_json).__name__ if json_parse_valid else None,
            "six_key_present": six_key_present,
            "raw_is_json_array": isinstance(decoded_json, list), "empty_output": not raw,
            "continuation_token_ids": continuation.tolist(),
            "reached_max_new_tokens": len(continuation) >= int(model_config["max_new_tokens"]),
            "truncated_json": (
                len(continuation) >= int(model_config["max_new_tokens"])
                and strict is None
            ),
            "malformed_object": isinstance(decoded_json, dict) and strict is None,
            "generation_seconds": time.perf_counter() - started,
            "decision_exact": field_exact["decision"],
            "tools_exact": field_exact["tools"],
            "citations_exact": field_exact["citations"],
            "resolved_entity_ids_exact": field_exact["resolved_entity_ids"],
            "unsupported_claims_exact": field_exact["unsupported_claims"],
            "all_six_fields_exact": all(field_exact.values()),
        }
        rows.append(row)
        with raw_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"calibration {len(rows)}/{len(tasks)} {task['example_id']}", flush=True)

    summary = {
        "schema": "ai-energy-internal-calibration-evaluation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selection_only": True, "dev_used": False, "final_test_used": False,
        "adapter": args.adapter.as_posix(), "split": args.split.as_posix(),
        "metrics": summarize(rows),
        "metrics_by_domain": {
            domain: summarize([row for row in rows if row["domain"] == domain])
            for domain in sorted({row["domain"] for row in rows})
        },
        "metrics_by_task_family": {
            family: summarize([row for row in rows if row["task_family"] == family])
            for family in sorted({row["task_family"] for row in rows})
        },
        "metrics_by_domain_group": {
            group: summarize([row for row in rows if domain_group(row["domain"]) == group])
            for group in sorted({domain_group(row["domain"]) for row in rows})
        },
    }
    (args.output / "summary_internal_calibration.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
