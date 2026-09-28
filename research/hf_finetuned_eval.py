"""Evaluate a QLoRA adapter with frozen D/E arms and v0.2.1 scoring."""
from __future__ import annotations

import argparse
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
from research.baseline_eval import _evidence_corpus, _structured_retrieval  # noqa: E402
from research.evaluation import bound_evidence, score_prediction  # noqa: E402
from research.hf_baseline_eval import aggregate, parse_json, prompt, read_jsonl  # noqa: E402

ARMS = ("D_QLORA_NO_EVIDENCE", "E_QLORA_EVIDENCE_PIPELINE")
EVALUATION_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
TRAINING_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()
    evaluation = json.loads(EVALUATION_CONFIG.read_text(encoding="utf-8"))
    training = json.loads(TRAINING_CONFIG.read_text(encoding="utf-8"))
    model_config = evaluation["model"]
    benchmark = ROOT / training["benchmark"]["dev" if args.split == "dev" else "final_test"]
    tasks = read_jsonl(benchmark)
    snapshot = json.loads((ROOT / "research/snapshots/v0.2/manifest.json").read_text(encoding="utf-8"))
    corpus = _evidence_corpus(snapshot)
    args.output.mkdir(parents=True, exist_ok=True)
    predictions_path = args.output / f"raw_predictions_{args.split}.jsonl"
    rows = read_jsonl(predictions_path) if predictions_path.is_file() else []
    completed = {(row["task_id"], row["arm"]) for row in rows}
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
    total = len(tasks) * len(ARMS)
    for task in tasks:
        for arm in ARMS:
            if (task["task_id"], arm) in completed:
                continue
            evidence = [] if arm == ARMS[0] else _structured_retrieval(task, corpus)
            evidence = bound_evidence(evidence, tokenizer, int(model_config["evidence_token_budget"]))
            input_ids = tokenizer.apply_chat_template(
                prompt(task, arm, evidence), tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
            ).to("cuda")
            if input_ids.shape[1] > int(model_config["max_input_tokens"]):
                raise RuntimeError(f"prompt exceeds frozen limit for {task['task_id']} {arm}")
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
            row: dict[str, Any] = {
                "task_id": task["task_id"], "category": task["category"],
                "task_family": (task.get("group") or {}).get("task_family", "unspecified"),
                "query": task["query"], "expected": task.get("expected") or {},
                "required_stores": task.get("required_stores") or [], "evaluation_split": args.split,
                "arm": arm, "model_id": model_config["model_id"], "revision": model_config["revision"],
                "adapter": str(args.adapter.as_posix()), "input_tokens": int(input_ids.shape[1]),
                "retrieved_evidence_ids": [item["evidence_id"] for item in evidence], "evidence": evidence,
                "raw_response": raw, "prediction": prediction,
                "score": score_prediction(task, prediction, evidence), "generation_seconds": duration,
            }
            rows.append(row)
            with predictions_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            print(f"finetuned {args.split} {len(rows)}/{total} {arm} {task['task_id']} {duration:.2f}s", flush=True)
    summary = {
        "schema": "ai-energy-hf-finetuned-evaluation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(), "split": args.split,
        "tasks": len(tasks), "predictions": len(rows), "adapter": str(args.adapter.as_posix()),
        "model_id": model_config["model_id"], "revision": model_config["revision"],
        "evaluation_contract_commit": "e832848f6352935fd8d9dea5ba2184c5acfe443d",
        "metrics": aggregate(rows),
        "metrics_by_category": {
            category: aggregate([row for row in rows if row["category"] == category])
            for category in sorted({row["category"] for row in rows})
        },
        "hpp_hydrology_subset": aggregate([
            row for row in rows if row.get("task_family") in {
                "hpp_hydrology_closure", "hpp_topology", "linked_station_temporal_coverage"
            }
        ]),
    }
    (args.output / f"summary_{args.split}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps({"split": args.split, "adapter": str(args.adapter), "metrics": summary["metrics"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
