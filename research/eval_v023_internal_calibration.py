"""Evaluate v0.2.3 internal JSON plus deterministic external envelope on unseen TRAIN calibration."""

from __future__ import annotations

import argparse
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import re
import sys
import time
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

from backend.agent_hub.deterministic_envelope import (  # noqa: E402
    EvidenceAlias,
    assemble_external_response,
    contains_opaque_identifier,
    parse_internal_response,
)


DEFAULT_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.3.json"
DEFAULT_SPLIT = ROOT / "research/training/v0.2.3/post_smoke_internal_calibration_split.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def token_f1(left: str, right: str) -> float:
    a = Counter(re.findall(r"\w+", left.casefold()))
    b = Counter(re.findall(r"\w+", right.casefold()))
    overlap = sum((a & b).values())
    if not a and not b:
        return 1.0
    if not overlap:
        return 0.0
    precision = overlap / sum(a.values())
    recall = overlap / sum(b.values())
    return 2 * precision * recall / (precision + recall)


def aliases_for(task: dict[str, Any]) -> tuple[EvidenceAlias, ...]:
    aliases = task["deterministic_envelope"]["aliases"]
    return tuple(
        EvidenceAlias(
            alias=alias,
            evidence_id=value["evidence_id"],
            stores=tuple(value.get("stores") or []),
            canonical_entity_ids=tuple(value.get("canonical_entity_ids") or []),
            source_asset_id=value.get("source_asset_id"),
        )
        for alias, value in sorted(aliases.items(), key=lambda item: int(item[0][1:]))
    )


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    count = len(rows)
    rate = lambda key: sum(bool(row[key]) for row in rows) / count if count else 0.0
    decisions = Counter(row["parsed_prediction"].get("decision") for row in rows)
    return {
        "examples": count,
        "json_parse_rate": rate("json_parse_valid"),
        "four_key_complete_rate": rate("four_key_present"),
        "strict_internal_schema_rate": rate("strict_schema_valid"),
        "decision_accuracy": rate("decision_exact"),
        "answer_exact_rate": rate("answer_exact"),
        "answer_token_f1_mean": sum(row["answer_token_f1"] for row in rows) / count if count else 0.0,
        "evidence_refs_exact_rate": rate("evidence_refs_exact"),
        "unsupported_claims_exact_rate": rate("unsupported_claims_exact"),
        "unknown_evidence_alias_count": sum(row["unknown_alias_count"] for row in rows),
        "duplicate_invalid_alias_count": sum(row["duplicate_alias_count"] for row in rows),
        "real_machine_ids_emitted": sum(row["machine_id_emitted"] for row in rows),
        "truncation_count": sum(row["truncated"] for row in rows),
        "id_repetition_loop_count": sum(row["id_repetition_loop"] for row in rows),
        "empty_or_crash_output_count": sum(row["empty_or_crash"] for row in rows),
        "envelope_reconstruction_error_count": sum(not row["envelope_valid"] for row in rows),
        "external_six_key_exact_rate": rate("external_exact"),
        "fabricated_tools_count": sum(row["fabricated_tools"] for row in rows),
        "fabricated_entity_ids_count": sum(row["fabricated_entity_ids"] for row in rows),
        "decision_distribution": dict(decisions),
        "single_decision_collapse": len(decisions) == 1 and len({row["expected"]["decision"] for row in rows}) > 1,
        "generation_seconds": sum(row["generation_seconds"] for row in rows),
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
    train = read_jsonl(ROOT / config["dataset"]["train"])
    tasks = [train[index] for index in split["calibration_indices"]]
    if [task["example_id"] for task in tasks] != split["calibration_example_ids"]:
        raise RuntimeError("CALIBRATION_INDEX_ID_MISMATCH")

    tokenizer = AutoTokenizer.from_pretrained(
        config["model"]["base_model"], revision=config["model"]["tokenizer_revision"],
        cache_dir=args.cache_dir, local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    quant = config["quantization"]
    base = AutoModelForCausalLM.from_pretrained(
        config["model"]["base_model"], revision=config["model"]["revision"],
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
    rows = read_jsonl(raw_path) if raw_path.is_file() else []
    completed = {row["example_id"] for row in rows}
    max_new_tokens = int(config["tokenization"]["max_target_tokens"])

    for task in tasks:
        if task["example_id"] in completed:
            continue
        input_ids = tokenizer.apply_chat_template(
            task["messages"][:-1], tokenize=True, add_generation_prompt=True,
            enable_thinking=False, return_tensors="pt",
        ).to("cuda")
        started = time.perf_counter()
        error = None
        try:
            with torch.inference_mode():
                generated = model.generate(
                    input_ids=input_ids,
                    attention_mask=torch.ones_like(input_ids),
                    max_new_tokens=max_new_tokens,
                    do_sample=False,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id,
                )
            continuation = generated[0, input_ids.shape[1]:]
            raw = tokenizer.decode(continuation, skip_special_tokens=True).strip()
        except Exception as exc:
            continuation = torch.tensor([], dtype=torch.long)
            raw = ""
            error = f"{type(exc).__name__}:{exc}"
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError:
            decoded = None
        prediction = decoded if isinstance(decoded, dict) else {}
        try:
            strict = parse_internal_response(raw)
            strict_error = None
        except (ValueError, json.JSONDecodeError) as exc:
            strict = None
            strict_error = f"{type(exc).__name__}:{exc}"
        expected = task["response"]
        expected_external = task["deterministic_envelope"]["expected_external_response"]
        envelope = None
        envelope_error = None
        if strict is not None:
            try:
                envelope = assemble_external_response(
                    strict,
                    aliases_for(task),
                    resolver_entity_ids=task["deterministic_envelope"].get("resolver_entity_ids") or [],
                )
            except ValueError as exc:
                envelope_error = f"{type(exc).__name__}:{exc}"
        violations = list(envelope.violations) if envelope else []
        machine_ids = re.findall(
            r"(?:ent|ev|asset|source_asset)_[0-9a-f]{16,}|[0-9a-f]{32,}", raw, re.I
        )
        external = envelope.response if envelope else {}
        row = {
            "example_id": task["example_id"], "domain": task["domain"],
            "task_family": task["task_family"], "behavior_class": task["behavior_class"],
            "expected": expected, "expected_external": expected_external,
            "raw_response": raw, "continuation_token_ids": continuation.tolist(),
            "parsed_prediction": prediction, "strict_prediction": strict,
            "strict_schema_error": strict_error, "generation_error": error,
            "json_parse_valid": decoded is not None,
            "four_key_present": isinstance(decoded, dict) and tuple(decoded) == ("decision", "answer", "evidence_refs", "unsupported_claims"),
            "strict_schema_valid": strict is not None,
            "decision_exact": prediction.get("decision") == expected["decision"],
            "answer_exact": prediction.get("answer") == expected["answer"],
            "answer_token_f1": token_f1(str(prediction.get("answer") or ""), expected["answer"]),
            "evidence_refs_exact": prediction.get("evidence_refs") == expected["evidence_refs"],
            "unsupported_claims_exact": prediction.get("unsupported_claims") == expected["unsupported_claims"],
            "unknown_alias_count": sum(item.startswith("UNKNOWN_EVIDENCE_ALIAS") for item in violations),
            "duplicate_alias_count": sum(item.startswith("DUPLICATE_EVIDENCE_ALIAS") for item in violations),
            "machine_id_emitted": contains_opaque_identifier(raw),
            "reached_max_new_tokens": len(continuation) >= max_new_tokens,
            "truncated": len(continuation) >= max_new_tokens and strict is None,
            "id_repetition_loop": any(machine_ids.count(value) >= 3 for value in set(machine_ids)),
            "empty_or_crash": not raw or error is not None,
            "envelope_valid": envelope is not None and not violations,
            "envelope_error": envelope_error,
            "external_response": external,
            "external_exact": external == expected_external,
            "fabricated_tools": bool(set(external.get("tools") or []) - set(expected_external["tools"])),
            "fabricated_entity_ids": bool(set(external.get("resolved_entity_ids") or []) - set(expected_external["resolved_entity_ids"])),
            "generation_seconds": time.perf_counter() - started,
        }
        rows.append(row)
        with raw_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"calibration {len(rows)}/{len(tasks)} {task['example_id']}", flush=True)

    metrics = summarize(rows)
    hard_gate = {
        "json_parse": metrics["json_parse_rate"] >= 0.99,
        "schema_complete": metrics["four_key_complete_rate"] >= 0.99,
        "unknown_aliases_zero": metrics["unknown_evidence_alias_count"] == 0,
        "duplicate_aliases_zero": metrics["duplicate_invalid_alias_count"] == 0,
        "machine_ids_zero": metrics["real_machine_ids_emitted"] == 0,
        "truncations_zero": metrics["truncation_count"] == 0,
        "id_loops_zero": metrics["id_repetition_loop_count"] == 0,
        "empty_crash_zero": metrics["empty_or_crash_output_count"] == 0,
        "no_single_decision_collapse": not metrics["single_decision_collapse"],
        "envelope_errors_zero": metrics["envelope_reconstruction_error_count"] == 0,
        "fabricated_tools_zero": metrics["fabricated_tools_count"] == 0,
        "fabricated_entity_ids_zero": metrics["fabricated_entity_ids_count"] == 0,
    }
    summary = {
        "schema": "ai-energy-v023-internal-calibration/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selection_only": True, "dev_used": False, "final_test_used": False,
        "adapter": args.adapter.as_posix(), "split": args.split.as_posix(),
        "metrics": metrics,
        "hpp_hydrology": summarize([
            row for row in rows if row["domain"] in {"hpp", "hpp_generation", "hpp_hydrology", "station_hydrology"}
        ]),
        "hard_gate": hard_gate,
        "hard_gate_pass": all(hard_gate.values()),
    }
    (args.output / "summary_internal_calibration.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["hard_gate_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
