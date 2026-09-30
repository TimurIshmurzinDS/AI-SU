"""Evaluate v0.2.4 on the training-only, facility-held-out calibration set."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.agent_hub.deterministic_envelope import assemble_external_response
from research.baseline_eval import _evidence_corpus, _structured_retrieval
from research.evaluation import bound_evidence, score_prediction
from research.evaluation import expected_entities
from research.hf_finetuned_eval_v023 import prompt
from research.semantic_evidence_projection_v026 import project_hpp_evidence
from research.semantic_evidence_projection_v027 import project_evidence as project_evidence_v027
from research.task_contract_v027 import augment_messages as add_v027_task_contract
from research.evidence_contract_v028 import (
    augment_messages as add_v028_task_contract,
    corpus as v028_corpus,
    project as project_evidence_v028,
    retrieve as retrieve_evidence_v028,
)
from research.evidence_contract_v029 import augment_messages as add_v029_task_contract
from research.v023_response_contract import parse_internal_response

CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.4.json"
TASKS = ROOT / "research/datasets/sft-v0.2.4/targeted_calibration.jsonl"
DEV_TASKS = ROOT / "research/benchmarks/v0.2.1/system_bench_dev.jsonl"
PARENT_TASKS = ROOT / "research/snapshots/v0.2/system_bench.jsonl"
TRAIN_DATASET = ROOT / "research/datasets/sft-v0.2.4/train.jsonl"
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def mean(rows: list[dict[str, Any]], key: str) -> float:
    return sum(int(row["score"][key]) for row in rows) / len(rows) if rows else 0.0


def generate_raw(model: Any, tokenizer: Any, messages: list[dict[str, str]], max_new_tokens: int) -> tuple[str, list[int], float]:
    input_ids = tokenizer.apply_chat_template(
        messages, tokenize=True, add_generation_prompt=True, enable_thinking=False, return_tensors="pt"
    ).to("cuda")
    started = time.perf_counter()
    with torch.inference_mode():
        generated = model.generate(
            input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
            max_new_tokens=max_new_tokens, do_sample=False,
            pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id,
        )
    token_ids = generated[0, input_ids.shape[1]:]
    return tokenizer.decode(token_ids, skip_special_tokens=True).strip(), token_ids.tolist(), time.perf_counter() - started


def add_v026_task_contract(messages: list[dict[str, str]], task: dict[str, Any]) -> None:
    family = str((task.get("group") or {}).get("task_family") or "")
    requirements = {
        "linked_station_temporal_coverage": (
            "Required answer fields: role, period_start, period_end, parameters. "
            "If observation_count_2024_plus is 0, decision must be INSUFFICIENT; "
            "still preserve the evidence-backed role and state that temporal coverage is absent."
        ),
        "generation_resolution": (
            "Required answer fields: fact_count, period_start_year, period_end_year, "
            "resolutions, sources, units. Preserve exact evidence values and do not downscale."
        ),
        "hpp_topology": (
            "Required answer fields: river_relations, reservoir_relations, blockers. "
            "Use only source-backed relations; an empty blocker list means none."
        ),
        "hpp_hydrology_closure": (
            "Required answer fields: station roles and blockers. Preserve the exact role token "
            "for the relevant stations and every blocker token; an empty blocker list means none."
        ),
    }
    instruction = requirements.get(family)
    if instruction:
        messages[-1]["content"] += (
            "\nTask-specific contract: " + instruction
            + " The answer value must remain one compact JSON string, never an object or list."
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--task-source", choices=("calibration", "targeted-train", "dev"), default="calibration")
    parser.add_argument("--semantic-projection", action="store_true")
    parser.add_argument("--task-contract-v026", action="store_true")
    parser.add_argument("--task-contract-v027", action="store_true")
    parser.add_argument("--semantic-projection-v027", action="store_true")
    parser.add_argument("--tasks-file", type=Path)
    parser.add_argument("--contract-v028", action="store_true")
    parser.add_argument("--contract-v029", action="store_true")
    parser.add_argument("--benchmark-v030", choices=("train", "calibration", "final"))
    parser.add_argument("--benchmark-v040", choices=("calibration", "final"))
    parser.add_argument("--schema-retry", action="store_true")
    parser.add_argument("--config", type=Path, default=CONFIG)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    final_test_path = ROOT / "research/benchmarks/v0.2.1/system_bench_test.jsonl"
    v030_path = (
        ROOT / f"research/benchmarks/v0.3.0/system_bench_{args.benchmark_v030}.jsonl"
        if args.benchmark_v030 else None
    )
    v040_path = (
        ROOT / f"research/benchmarks/v0.4.0/system_bench_{args.benchmark_v040}.jsonl"
        if args.benchmark_v040 else None
    )
    if v030_path and v040_path:
        raise ValueError("ONLY_ONE_VERSIONED_BENCHMARK_MAY_BE_SELECTED")
    is_final_test = bool(
        (args.tasks_file and args.tasks_file.resolve() == final_test_path.resolve())
        or args.benchmark_v030 == "final"
        or args.benchmark_v040 == "final"
    )
    if v040_path:
        tasks = read_jsonl(v040_path)
    elif v030_path:
        tasks = read_jsonl(v030_path)
    elif args.tasks_file:
        tasks = read_jsonl(args.tasks_file)
    elif args.task_source == "calibration":
        tasks = read_jsonl(TASKS)
    elif args.task_source == "dev":
        tasks = read_jsonl(DEV_TASKS)
    else:
        task_ids = {
            str((row.get("lineage") or {}).get("benchmark_task_id"))
            for row in read_jsonl(TRAIN_DATASET)
            if str(row.get("example_id") or "").startswith("v024-benchmark-train-")
        }
        tasks = [row for row in read_jsonl(PARENT_TASKS) if row["task_id"] in task_ids]
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    if args.contract_v028 and args.contract_v029:
        raise ValueError("ONLY_ONE_EVIDENCE_CONTRACT_MAY_BE_SELECTED")
    corpus = v028_corpus(snapshot) if (args.contract_v028 or args.contract_v029) else _evidence_corpus(snapshot)
    args.output.mkdir(parents=True, exist_ok=True)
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
            load_in_4bit=True, bnb_4bit_quant_type=quant["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=quant["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
        dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    )
    model = PeftModel.from_pretrained(base, args.adapter.resolve(), is_trainable=False)
    model.eval()
    rows = []
    for index, task in enumerate(tasks, 1):
        evidence = (
            retrieve_evidence_v028(task, corpus)
            if (args.contract_v028 or args.contract_v029) else _structured_retrieval(task, corpus)
        )
        if args.semantic_projection:
            evidence = project_hpp_evidence(task, evidence)
        if args.semantic_projection_v027:
            evidence = project_evidence_v027(task, evidence)
        if args.contract_v028 or args.contract_v029:
            evidence = project_evidence_v028(task, evidence)
        evidence = bound_evidence(evidence, tokenizer, 1400)
        messages, aliases, resolved = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", evidence)
        if args.task_contract_v026:
            add_v026_task_contract(messages, task)
        if args.task_contract_v027:
            add_v027_task_contract(messages, task)
        if args.contract_v028:
            add_v028_task_contract(messages, task)
        if args.contract_v029:
            add_v029_task_contract(messages, task)
        raw, token_ids, generation_seconds = generate_raw(
            model, tokenizer, messages, int(config["tokenization"]["max_target_tokens"])
        )
        initial_raw = raw
        initial_token_ids = token_ids
        schema_retry_used = False
        schema_retry_recovered = False
        parse_error = None
        try:
            internal = parse_internal_response(raw)
            envelope = assemble_external_response(internal, aliases, resolver_entity_ids=resolved)
            prediction, violations = envelope.response, list(envelope.violations)
        except (ValueError, json.JSONDecodeError) as exc:
            initial_parse_error = f"{type(exc).__name__}:{exc}"
            if args.schema_retry:
                schema_retry_used = True
                retry_messages = [dict(message) for message in messages]
                retry_messages[-1]["content"] += (
                    "\nSTRICT FORMAT RETRY: start the response from scratch. Return one complete valid JSON "
                    "object with exactly these top-level keys in this order: decision, answer, evidence_refs, "
                    "unsupported_claims. Put evidence aliases only in evidence_refs. Do not repeat a field, "
                    "label or token sequence. No markdown or extra text."
                )
                raw, token_ids, retry_seconds = generate_raw(
                    model, tokenizer, retry_messages, int(config["tokenization"]["max_target_tokens"])
                )
                generation_seconds += retry_seconds
                try:
                    internal = parse_internal_response(raw)
                    envelope = assemble_external_response(internal, aliases, resolver_entity_ids=resolved)
                    prediction, violations = envelope.response, list(envelope.violations)
                    schema_retry_recovered = True
                except (ValueError, json.JSONDecodeError) as retry_exc:
                    internal, violations = {}, []
                    prediction = {"decision": "INSUFFICIENT", "answer": raw, "citations": [], "tools": [], "resolved_entity_ids": resolved, "unsupported_claims": ["INVALID_INTERNAL_MODEL_OUTPUT"]}
                    parse_error = f"{type(retry_exc).__name__}:{retry_exc}"
            else:
                internal, violations = {}, []
                prediction = {"decision": "INSUFFICIENT", "answer": raw, "citations": [], "tools": [], "resolved_entity_ids": resolved, "unsupported_claims": ["INVALID_INTERNAL_MODEL_OUTPUT"]}
                parse_error = initial_parse_error
        row = {
            "task_id": task["task_id"],
            "task_family": task.get("task_family") or (task.get("group") or {}).get("task_family"),
            "query": task["query"], "expected": task.get("expected") or {},
            "evidence": evidence, "raw_response": raw, "continuation_token_ids": token_ids,
            "initial_raw_response": initial_raw, "initial_continuation_token_ids": initial_token_ids,
            "schema_retry_used": schema_retry_used, "schema_retry_recovered": schema_retry_recovered,
            "internal_prediction": internal, "prediction": prediction, "parse_error": parse_error,
            "alias_violations": violations, "score": score_prediction(task, prediction, evidence),
            "generation_seconds": generation_seconds,
        }
        rows.append(row)
        print(f"targeted calibration {index}/{len(tasks)} {task['task_id']}", flush=True)
    path = args.output / "raw_predictions.jsonl"
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    taxonomy = Counter()
    for row in rows:
        taxonomy.update(row["score"]["unsupported_taxonomy"])
    summary = {
        "schema": "ai-energy-v024-targeted-calibration/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "tasks": len(rows), "task_source": "final-test" if is_final_test else args.task_source,
        "dev_used": args.task_source == "dev", "final_test_used": is_final_test,
        "adapter": args.adapter.as_posix(), "config": args.config.as_posix(),
        "semantic_projection": args.semantic_projection,
        "task_contract_v026": args.task_contract_v026,
        "task_contract_v027": args.task_contract_v027,
        "semantic_projection_v027": args.semantic_projection_v027,
        "contract_v028": args.contract_v028,
        "contract_v029": args.contract_v029,
        "benchmark_v030": args.benchmark_v030,
        "benchmark_v040": args.benchmark_v040,
        "schema_retry": args.schema_retry,
        "metrics": {key: mean(rows, key) for key in (
            "decision_correct", "answer_correct", "entity_resolution_correct", "store_selection_correct",
            "retrieval_success", "provenance_correct", "numerical_correct", "temporal_correct",
            "semantic_correct", "relation_correct", "faithful",
        )},
        "parse_errors": sum(row["parse_error"] is not None for row in rows),
        "initial_parse_errors": sum(row["schema_retry_used"] for row in rows),
        "schema_retries_recovered": sum(row["schema_retry_recovered"] for row in rows),
        "alias_violations": sum(len(row["alias_violations"]) for row in rows),
        "unsupported_taxonomy": dict(taxonomy),
    }
    if args.task_contract_v026 or args.task_contract_v027 or args.contract_v028 or args.contract_v029:
        per_row = []
        for row in rows:
            expected_ids = expected_entities({"expected": row["expected"]})
            resolved_ids = {str(value) for value in row["prediction"].get("resolved_entity_ids") or []}
            entity_coverage = not expected_ids or expected_ids.issubset(resolved_ids)
            score = row["score"]
            system_answer = bool(
                score["decision_correct"] and entity_coverage and score["numerical_correct"]
                and score["temporal_correct"] and score["semantic_correct"]
            )
            per_row.append((entity_coverage, system_answer))
        summary["v026_metrics"] = {
            "entity_coverage_correct": sum(int(value[0]) for value in per_row) / len(per_row),
            "system_answer_correct": sum(int(value[1]) for value in per_row) / len(per_row),
            "model_owned_quality": sum(
                summary["metrics"][key]
                for key in ("decision_correct", "numerical_correct", "temporal_correct", "semantic_correct", "faithful")
            ) / 5,
            "entity_rule": "expected relation entities must be a subset of resolved entities; query facility may also be present",
        }
    answer_gate = (
        summary.get("v026_metrics", {}).get("system_answer_correct")
        if (args.task_contract_v026 or args.task_contract_v027 or args.contract_v028 or args.contract_v029)
        else summary["metrics"]["answer_correct"]
    )
    summary["gate_90_pass"] = (
        answer_gate >= 0.9
        and summary["metrics"]["faithful"] == 1.0
        and summary["parse_errors"] == 0 and summary["alias_violations"] == 0
    )
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
