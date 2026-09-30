"""Run controlled DEV-only evidence ablations for the selected QLoRA adapter."""
from __future__ import annotations

import argparse
import copy
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.baseline_eval import _evidence_corpus, _ordinary_retrieval, _structured_retrieval  # noqa: E402
from research.evaluation import bound_evidence, score_prediction  # noqa: E402
from research.hf_baseline_eval import aggregate, parse_json, prompt, read_jsonl  # noqa: E402

EVALUATION_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
TRAINING_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"
VARIANTS = (
    "NO_KG", "NO_DWH", "NO_GIS", "NO_PROVENANCE", "NO_SUFFICIENCY",
    "NO_ENTITY_RESOLUTION", "ORDINARY_RETRIEVAL_ONLY", "NO_KG_RELATIONS",
    "NO_HPP_HYDROLOGY_ANALYTICAL_LAYER",
)
HPP_FAMILIES = {"hpp_hydrology_closure", "hpp_topology", "linked_station_temporal_coverage"}
KEYWORDS = {
    "NO_KG": ("relation", "river", "reservoir", "station_roles", "topology"),
    "NO_DWH": ("generation", "observation", "value", "capacity", "fact_count", "period", "unit"),
    "NO_GIS": ("geometry", "spatial", "latitude", "longitude", "coordinate", "bbox"),
    "NO_PROVENANCE": ("source", "asset", "checksum", "locator", "publication", "retrieved"),
    "NO_SUFFICIENCY": ("blocker", "closure_status", "sufficiency", "missing", "status"),
    "NO_ENTITY_RESOLUTION": ("entity_id", "canonical", "alias", "name"),
    "NO_KG_RELATIONS": ("relation", "river", "reservoir", "station_roles", "topology"),
    "NO_HPP_HYDROLOGY_ANALYTICAL_LAYER": (
        "generation_2024_plus", "analytical", "overlap", "association", "lag", "feature", "aligned"
    ),
}
STORE = {
    "NO_KG": "graphdb", "NO_DWH": "dwh", "NO_GIS": "gis", "NO_PROVENANCE": "provenance",
}


def remove_keys(value: Any, keywords: tuple[str, ...]) -> Any:
    if isinstance(value, dict):
        return {key: remove_keys(item, keywords) for key, item in value.items()
                if not any(token in key.casefold() for token in keywords)}
    if isinstance(value, list):
        return [remove_keys(item, keywords) for item in value]
    return value


def ablate(evidence: list[dict[str, Any]], variant: str) -> list[dict[str, Any]]:
    if variant == "ORDINARY_RETRIEVAL_ONLY":
        return evidence
    result = []
    keywords = KEYWORDS[variant]
    for source in evidence:
        item = copy.deepcopy(source)
        if variant in STORE:
            item["stores"] = [store for store in item.get("stores", []) if store != STORE[variant]]
        try:
            content = json.loads(item["content"])
        except (json.JSONDecodeError, TypeError):
            content = {"text": item.get("content", "")}
        item["content"] = json.dumps(remove_keys(content, keywords), ensure_ascii=False, sort_keys=True)
        result.append(item)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "research/runs/ablation-v0.2.1")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()
    evaluation = json.loads(EVALUATION_CONFIG.read_text(encoding="utf-8"))
    training = json.loads(TRAINING_CONFIG.read_text(encoding="utf-8"))
    model_config = evaluation["model"]
    tasks = read_jsonl(ROOT / training["benchmark"]["dev"])
    snapshot = json.loads((ROOT / "research/snapshots/v0.2/manifest.json").read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)
    args.output.mkdir(parents=True, exist_ok=True)
    output = args.output / "raw_predictions_dev.jsonl"
    result_rows = read_jsonl(output) if output.exists() else []
    completed = {(row["task_id"], row["arm"]) for row in result_rows}
    tokenizer = AutoTokenizer.from_pretrained(
        model_config["model_id"], revision=model_config["tokenizer_revision"],
        cache_dir=args.cache_dir, local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    q = training["quantization"]
    base = AutoModelForCausalLM.from_pretrained(
        model_config["model_id"], revision=model_config["revision"],
        cache_dir=args.cache_dir, local_files_only=True,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type=q["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=q["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ), dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    )
    model = PeftModel.from_pretrained(base, args.adapter.resolve(), is_trainable=False)
    model.eval()
    planned = [(task, variant) for variant in VARIANTS for task in tasks
               if variant not in {"NO_KG_RELATIONS", "NO_HPP_HYDROLOGY_ANALYTICAL_LAYER"}
               or (task.get("group") or {}).get("task_family") in HPP_FAMILIES]
    total = len(planned)
    for task, variant in planned:
        arm = f"ABLATION_{variant}"
        if (task["task_id"], arm) in completed:
            continue
        original = (_ordinary_retrieval(task["query"], corpus) if variant == "ORDINARY_RETRIEVAL_ONLY"
                    else _structured_retrieval(task, corpus))
        evidence = ablate(original, variant)
        evidence = bound_evidence(evidence, tokenizer, int(model_config["evidence_token_budget"]))
        input_ids = tokenizer.apply_chat_template(
            prompt(task, "E_QLORA_EVIDENCE_PIPELINE", evidence), tokenize=True,
            add_generation_prompt=True, enable_thinking=False, return_tensors="pt",
        ).to("cuda")
        if input_ids.shape[1] > int(model_config["max_input_tokens"]):
            raise RuntimeError(f"ablation prompt exceeds frozen limit: {task['task_id']} {variant}")
        started = time.perf_counter()
        with torch.inference_mode():
            generated = model.generate(
                input_ids=input_ids, attention_mask=torch.ones_like(input_ids),
                max_new_tokens=int(model_config["max_new_tokens"]), do_sample=False,
                pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id,
            )
        duration = time.perf_counter() - started
        raw = tokenizer.decode(generated[0, input_ids.shape[1]:], skip_special_tokens=True).strip()
        prediction = parse_json(raw)
        row = {
            "task_id": task["task_id"], "category": task["category"],
            "task_family": (task.get("group") or {}).get("task_family", "unspecified"),
            "query": task["query"], "expected": task.get("expected") or {},
            "required_stores": task.get("required_stores") or [], "evaluation_split": "dev",
            "arm": arm, "ablation": variant, "model_id": model_config["model_id"],
            "revision": model_config["revision"], "adapter": str(args.adapter.as_posix()),
            "input_tokens": int(input_ids.shape[1]),
            "retrieved_evidence_ids": [item["evidence_id"] for item in evidence],
            "evidence": evidence, "raw_response": raw, "prediction": prediction,
            "score": score_prediction(task, prediction, evidence), "generation_seconds": duration,
        }
        result_rows.append(row)
        with output.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"ablation {len(result_rows)}/{total} {variant} {task['task_id']} {duration:.2f}s", flush=True)
    summary = {
        "schema": "ai-energy-ablation-evaluation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(), "split": "dev",
        "selected_checkpoint": 300, "evaluation_contract_commit": "e832848f6352935fd8d9dea5ba2184c5acfe443d",
        "full_evidence_reused_from": "research/runs/finetuned-dev/checkpoint-300/summary_dev.json",
        "ablation_isolation": "One evidence property removed per arm; prompt/scorer/generation unchanged.",
        "metrics": aggregate(result_rows),
    }
    (args.output / "summary_dev.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary["metrics"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
