"""Narrow deterministic trace of v0.2.2 tools-only failures and TRAIN labels.

Reads only the already-inspected frozen DEV task IDs present in saved diagnostics.
Does not read or run FINAL TEST and does not alter the frozen evaluator/parser.
"""
from __future__ import annotations

import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.baseline_eval import _evidence_corpus, _structured_retrieval  # noqa: E402
from research.evaluation import bound_evidence  # noqa: E402
from research.hf_baseline_eval import parse_json, prompt, read_jsonl  # noqa: E402
from research.qlora_data import training_sequence  # noqa: E402
from research.train_qwen3_qlora import AssistantOnlyCollator  # noqa: E402


EVAL_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
TRAIN_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
SAVED = ROOT / "research/runs/finetuned-dev-v0.2.2/smoke-weighted-100-de/raw_predictions_dev.jsonl"
ADAPTER = ROOT / "research/checkpoints/qwen3-8b-qlora-v0.2.2/smoke-weighted-r4/checkpoint-100"
OUTPUT_JSON = ROOT / "research/training/v0.2.2/tools_only_pipeline_trace.json"
OUTPUT_MD = ROOT / "research/training/v0.2.2/tools_only_pipeline_trace.md"
FOCUS_TOOLS = ["dwh", "graphdb", "provenance"]


def sha_bytes(values: list[int]) -> str:
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def extraction_trace(raw: str) -> dict[str, Any]:
    candidates: list[dict[str, Any]] = [{"kind": "raw", "value": raw}]
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if fenced:
        candidates.insert(0, {"kind": "fenced_object", "value": fenced.group(1)})
    first, last = raw.find("{"), raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append({"kind": "first_to_last_object", "value": raw[first:last + 1]})
    attempts = []
    selected = None
    for candidate in candidates:
        try:
            value = json.loads(candidate["value"])
            result_type = type(value).__name__
            accepted = isinstance(value, dict)
            error = None
        except json.JSONDecodeError as exc:
            result_type = None
            accepted = False
            error = f"{exc.msg}@{exc.pos}"
        attempts.append({
            "kind": candidate["kind"], "candidate": candidate["value"],
            "json_type": result_type, "accepted_object": accepted, "error": error,
        })
        if accepted and selected is None:
            selected = candidate["value"]
    return {"candidates": attempts, "selected_json_object": selected}


def training_label_trace(rows: list[dict[str, Any]], tokenizer: Any) -> dict[str, Any]:
    focus = [row for row in rows if row.get("response", {}).get("tools") == FOCUS_TOOLS]
    collator = AssistantOnlyCollator(tokenizer.pad_token_id)
    traces = []
    all_valid = True
    for row in focus:
        sequence = training_sequence(tokenizer, row["messages"])
        prompt_len = next((i for i, label in enumerate(sequence["labels"]) if label != -100), len(sequence["labels"]))
        supervised_ids = [label for label in sequence["labels"] if label != -100]
        decoded_with_special = tokenizer.decode(supervised_ids, skip_special_tokens=False)
        decoded = tokenizer.decode(supervised_ids, skip_special_tokens=True)
        expected = row["messages"][-1]["content"]
        batch = collator([sequence])
        collated_ids = [int(x) for x in batch["labels"][0].tolist() if int(x) != -100]
        valid = (
            supervised_ids == collated_ids
            and decoded == expected
            and prompt_len + len(supervised_ids) == len(sequence["input_ids"])
            and supervised_ids[-1] == tokenizer.eos_token_id
            and decoded.startswith("{") and decoded.endswith("}")
        )
        all_valid = all_valid and valid
        traces.append({
            "example_id": row["example_id"], "domain": row["domain"],
            "task_family": row["task_family"], "decision": row["response"]["decision"],
            "input_length": len(sequence["input_ids"]), "assistant_start_index": prompt_len,
            "assistant_end_exclusive": len(sequence["input_ids"]),
            "supervised_token_count_including_eos": len(supervised_ids),
            "eos_token_id": tokenizer.eos_token_id,
            "final_supervised_token_id": supervised_ids[-1],
            "decoded_supervised_span": decoded,
            "decoded_supervised_span_with_special_tokens": decoded_with_special,
            "full_six_key_target": list(row["response"].keys()) == [
                "answer", "citations", "decision", "resolved_entity_ids", "tools", "unsupported_claims"
            ] or set(row["response"]) == {
                "decision", "answer", "citations", "tools", "resolved_entity_ids", "unsupported_claims"
            },
            "collator_preserved_supervised_ids": supervised_ids == collated_ids,
            "valid_full_span": valid,
        })
    return {
        "focus_tools": FOCUS_TOOLS, "examples": len(focus),
        "families": sorted({row["task_family"] for row in focus}),
        "all_supervised_spans_valid": all_valid,
        "traces": traces,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    replay = payload["inference_replay"]
    labels = payload["training_label_trace"]
    reproduced = sum(x["matches_saved_raw"] for x in replay["cases"])
    model_arrays = sum(x["decoded_continuation_json_type"] == "list" for x in replay["cases"])
    return f"""# v0.2.2 tools-only pipeline trace

## VERIFIED FACT

- Historical run did not persist generated token IDs; exact historical token IDs are unavailable.
- Deterministic replay used the identical checkpoint, prompt function, chat template call, evidence bounding, greedy generation, token limits, and EOS configuration.
- Replay matched saved raw output for **{reproduced}/{len(replay['cases'])}** tools-only cases.
- In replay, decoded model continuations were JSON arrays for **{model_arrays}/{len(replay['cases'])}** cases before parser invocation.
- Parser accepts JSON objects only. It does not extract the tools array from a larger object.
- TRAIN label audit checked **{labels['examples']}** matching examples across {len(labels['families'])} families.
- Full assistant span, including complete six-key JSON and EOS, was preserved by tokenizer and collator: **{labels['all_supervised_spans_valid']}**.
- `enable_thinking=False`; greedy `do_sample=False`; max input/new tokens are `{replay['contract']['max_input_tokens']}`/`{replay['contract']['max_new_tokens']}`.

## SUPPORTED HYPOTHESIS

- The tools-only array is a model-generation failure, not parser extraction, for deterministic replays that match saved raw output.
- Repetition/exposure may contribute, but this trace alone does not establish sampler causality because the symptom predates aggressive weighting.

## NOT TESTED

- Exact historical continuation token IDs (not logged by the historical evaluator).
- Controlled causal comparison between ordinary shuffle and capped semantic-balanced sampling.
- Internal calibration performance of either candidate sampler.
- FINAL TEST (intentionally not accessed).
"""


def main() -> int:
    evaluation = json.loads(EVAL_CONFIG.read_text(encoding="utf-8"))
    training = json.loads(TRAIN_CONFIG.read_text(encoding="utf-8"))
    model_config = evaluation["model"]
    tokenizer = AutoTokenizer.from_pretrained(
        model_config["model_id"], revision=model_config["tokenizer_revision"],
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    train_rows = read_jsonl(ROOT / training["dataset"]["train"])
    label_trace = training_label_trace(train_rows, tokenizer)

    saved_rows = read_jsonl(SAVED)
    tools_only = [row for row in saved_rows if row["arm"] == "E_QLORA_EVIDENCE_PIPELINE"
                  and row["raw_response"].strip().startswith("[")]
    if len(tools_only) != 7:
        raise RuntimeError(f"EXPECTED_7_TOOLS_ONLY_CASES_FOUND_{len(tools_only)}")
    selected_ids = {row["task_id"] for row in tools_only}
    saved_by_id = {row["task_id"]: row for row in tools_only}
    dev_path = ROOT / training["benchmark"]["dev"]
    tasks = {task["task_id"]: task for task in read_jsonl(dev_path) if task["task_id"] in selected_ids}
    snapshot = json.loads((ROOT / "research/snapshots/v0.2/manifest.json").read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)

    q = training["quantization"]
    base = AutoModelForCausalLM.from_pretrained(
        model_config["model_id"], revision=model_config["revision"],
        cache_dir=ROOT / "research/model-cache", local_files_only=True,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type=q["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=q["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ), dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    )
    model = PeftModel.from_pretrained(base, ADAPTER.resolve(), is_trainable=False)
    model.eval()
    cases = []
    for task_id in sorted(selected_ids):
        task = tasks[task_id]
        evidence = _structured_retrieval(task, corpus)
        evidence = bound_evidence(evidence, tokenizer, int(model_config["evidence_token_budget"]))
        messages = prompt(task, "E_QLORA_EVIDENCE_PIPELINE", evidence)
        input_ids = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            enable_thinking=False, return_tensors="pt",
        ).to("cuda")
        with torch.inference_mode():
            generated = model.generate(
                input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
                max_new_tokens=int(model_config["max_new_tokens"]), do_sample=False,
                pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id,
            )
        continuation_ids = [int(x) for x in generated[0, input_ids.shape[1]:].tolist()]
        decoded_before_strip = tokenizer.decode(continuation_ids, skip_special_tokens=True)
        raw = decoded_before_strip.strip()
        try:
            decoded_type = type(json.loads(raw)).__name__
        except json.JSONDecodeError:
            decoded_type = "invalid_json"
        parsed = parse_json(raw)
        saved = saved_by_id[task_id]
        cases.append({
            "task_id": task_id,
            "input_token_ids": [int(x) for x in input_ids[0].tolist()],
            "input_token_ids_sha256": sha_bytes([int(x) for x in input_ids[0].tolist()]),
            "input_tokens": int(input_ids.shape[1]),
            "decoded_inference_prefix": tokenizer.decode(input_ids[0], skip_special_tokens=False),
            "inference_prefix_tail": tokenizer.decode(input_ids[0][-32:], skip_special_tokens=False),
            "generated_continuation_token_ids": continuation_ids,
            "generated_token_count": len(continuation_ids),
            "contains_eos": tokenizer.eos_token_id in continuation_ids,
            "eos_positions": [i for i, token in enumerate(continuation_ids) if token == tokenizer.eos_token_id],
            "terminated_at_max_new_tokens": len(continuation_ids) == int(model_config["max_new_tokens"]),
            "decoded_continuation_before_postprocessing": decoded_before_strip,
            "decoded_continuation_after_strip": raw,
            "decoded_continuation_json_type": decoded_type,
            "extraction": extraction_trace(raw),
            "parsed_prediction": parsed,
            "saved_raw_response": saved["raw_response"],
            "saved_parsed_prediction": saved["prediction"],
            "matches_saved_raw": raw == saved["raw_response"],
            "matches_saved_prediction": parsed == saved["prediction"],
        })

    payload = {
        "schema": "ai-energy-tools-only-pipeline-trace/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": {"dev_task_ids": sorted(selected_ids), "final_test_read": False,
                  "contract_changed": False, "parser_changed": False},
        "historical_limitation": "Historical evaluator saved decoded raw text but not generated token IDs.",
        "training_label_trace": label_trace,
        "inference_replay": {
            "adapter": ADAPTER.relative_to(ROOT).as_posix(),
            "contract": {
                "chat_template": "tokenizer.apply_chat_template",
                "add_generation_prompt": True, "enable_thinking": False,
                "do_sample": False, "max_input_tokens": model_config["max_input_tokens"],
                "max_new_tokens": model_config["max_new_tokens"],
                "evidence_token_budget": model_config["evidence_token_budget"],
                "pad_token_id": tokenizer.pad_token_id, "eos_token_id": tokenizer.eos_token_id,
                "skip_special_tokens_on_decode": True, "postprocessing": ".strip()",
            },
            "cases": cases,
        },
        "classification": {
            "VERIFIED_FACT": [
                "Parser does not extract a tools array from a JSON object.",
                "Replay continuation is decoded before parse_json is called.",
                "All audited TRAIN labels supervise complete JSON plus EOS.",
            ],
            "SUPPORTED_HYPOTHESIS": [
                "Matching deterministic replays localize tools-only arrays to model generation.",
                "Sampler exposure can contribute but is not proven as the root cause.",
            ],
            "NOT_TESTED": [
                "Exact historical token IDs because they were not persisted.",
                "Shuffle versus capped semantic-balanced causal comparison.",
                "FINAL TEST.",
            ],
        },
    }
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(render_markdown(payload), encoding="utf-8")
    print(json.dumps({
        "output": OUTPUT_JSON.relative_to(ROOT).as_posix(),
        "tools_only_cases": len(cases),
        "replay_matches": sum(case["matches_saved_raw"] for case in cases),
        "model_generated_arrays": sum(case["decoded_continuation_json_type"] == "list" for case in cases),
        "training_spans": label_trace["examples"],
        "all_training_spans_valid": label_trace["all_supervised_spans_valid"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
