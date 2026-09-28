"""Evaluate frozen A/B/C arms with the exact pinned Hugging Face base model."""
from __future__ import annotations

import argparse
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.baseline_eval import _evidence_corpus, _ordinary_retrieval, _structured_retrieval  # noqa: E402
from research.evaluation import bound_evidence, score_prediction  # noqa: E402

ARMS = ("A_BASE_NO_EVIDENCE", "B_BASE_ORDINARY_RETRIEVAL", "C_BASE_EVIDENCE_PIPELINE")
DEFAULT_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
TRAINING_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def parse_json(raw: str) -> dict[str, Any]:
    candidates = [raw]
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if fenced:
        candidates.insert(0, fenced.group(1))
    first, last = raw.find("{"), raw.rfind("}")
    if first >= 0 and last > first:
        candidates.append(raw[first:last + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
            if isinstance(value, dict):
                citations = []
                for item in value.get("citations") or []:
                    citations.append(str(item.get("source")) if isinstance(item, dict) else str(item))
                value["citations"] = citations
                value["tools"] = [str(item) for item in value.get("tools") or []]
                value["resolved_entity_ids"] = [str(item) for item in value.get("resolved_entity_ids") or []]
                if not value.get("claims") and value.get("answer"):
                    value["claims"] = [{"text": str(value["answer"]), "citations": citations}]
                return value
        except json.JSONDecodeError:
            continue
    return {
        "decision": "INSUFFICIENT", "answer": raw, "citations": [], "tools": [],
        "resolved_entity_ids": [], "claims": [], "unsupported_claims": ["NON_JSON_MODEL_OUTPUT"],
    }


def prompt(task: dict[str, Any], arm: str, evidence: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = "\n\n".join(
        f"[{item['evidence_id']}] stores={','.join(item['stores'])}\n{item['content']}"
        for item in evidence
    )
    return [
        {"role": "system", "content": (
            "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. "
            "Return one JSON object only and no chain-of-thought. Use only supplied evidence. Never infer "
            "identity from proximity/name similarity and never treat missing values as zero. Decisions are "
            "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Each factual claim must cite supplied evidence."
        )},
        {"role": "user", "content": (
            f"Question: {task['query']}\nEvidence mode: {arm}\nEvidence:\n"
            f"{context if context else '[none supplied]'}\n"
            "Return exactly six keys: decision, answer, citations, tools, resolved_entity_ids, unsupported_claims. "
            "Be compact: answer <=35 words. citations and tools are arrays of strings only. "
            "tools must contain exactly the stores needed to answer."
        )},
    ]


def aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_arm: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        by_arm[row["arm"]].append(row)
    result = {}
    for arm, values in sorted(by_arm.items()):
        scores = [row["score"] for row in values]
        scalar = [key for key, value in scores[0].items() if isinstance(value, int)
                  and key not in {"expected_abstain", "predicted_abstain", "abstention_true_positive",
                                  "unsupported_assertion_count"}]
        expected_positive = sum(score["expected_abstain"] for score in scores)
        predicted_positive = sum(score["predicted_abstain"] for score in scores)
        true_positive = sum(score["abstention_true_positive"] for score in scores)
        precision = true_positive / predicted_positive if predicted_positive else 0.0
        recall = true_positive / expected_positive if expected_positive else 0.0
        taxonomy = Counter()
        for score in scores:
            taxonomy.update(score["unsupported_taxonomy"])
        result[arm] = {
            "n": len(values),
            **{key: sum(score[key] for score in scores) / len(scores) for key in scalar},
            "abstention_precision": precision, "abstention_recall": recall,
            "abstention_f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
            "unsupported_assertion_rate": sum(score["unsupported_assertion_count"] > 0 for score in scores) / len(scores),
            "unsupported_taxonomy": dict(taxonomy),
            "mean_generation_seconds": sum(row["generation_seconds"] for row in values) / len(values),
        }
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "research/runs/baseline-v0.2.1")
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    parser.add_argument("--max-new-tokens", type=int)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    evaluation_config = json.loads(args.config.read_text(encoding="utf-8"))
    training_config = json.loads(TRAINING_CONFIG.read_text(encoding="utf-8"))
    benchmark = ROOT / training_config["benchmark"]["dev" if args.split == "dev" else "final_test"]
    model_config = evaluation_config["model"]
    max_new_tokens = args.max_new_tokens or int(model_config["max_new_tokens"])
    tasks = read_jsonl(benchmark)
    if args.limit is not None:
        tasks = tasks[:args.limit]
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
    q = training_config["quantization"]
    model = AutoModelForCausalLM.from_pretrained(
        model_config["model_id"], revision=model_config["revision"],
        cache_dir=args.cache_dir, local_files_only=True,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type=q["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=q["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ), dtype=torch.bfloat16, device_map={"": 0}, attn_implementation="sdpa",
    )
    model.eval()
    total = len(tasks) * len(ARMS)
    for task in tasks:
        for arm in ARMS:
            if (task["task_id"], arm) in completed:
                continue
            evidence = ([] if arm == ARMS[0] else
                        _ordinary_retrieval(task["query"], corpus) if arm == ARMS[1] else
                        _structured_retrieval(task, corpus))
            evidence = bound_evidence(evidence, tokenizer, int(model_config["evidence_token_budget"]))
            messages = prompt(task, arm, evidence)
            input_ids = tokenizer.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
            ).to("cuda")
            if input_ids.shape[1] > int(model_config["max_input_tokens"]):
                raise RuntimeError(
                    f"bounded prompt exceeds max_input_tokens: {input_ids.shape[1]} > "
                    f"{model_config['max_input_tokens']} for {task['task_id']} {arm}"
                )
            attention_mask = torch.ones_like(input_ids)
            started = time.perf_counter()
            with torch.inference_mode():
                generated = model.generate(
                    input_ids=input_ids, attention_mask=attention_mask,
                    max_new_tokens=max_new_tokens, do_sample=False,
                    pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id,
                )
            duration = time.perf_counter() - started
            raw = tokenizer.decode(generated[0, input_ids.shape[1]:], skip_special_tokens=True).strip()
            prediction = parse_json(raw)
            row = {
                "task_id": task["task_id"], "category": task["category"],
                "task_family": (task.get("group") or {}).get("task_family", "unspecified"),
                "query": task["query"], "expected": task.get("expected") or {},
                "required_stores": task.get("required_stores") or [],
                "evaluation_split": args.split, "arm": arm,
                "model_id": model_config["model_id"], "revision": model_config["revision"],
                "retrieved_evidence_ids": [item["evidence_id"] for item in evidence],
                "input_tokens": int(input_ids.shape[1]),
                "evidence": evidence, "raw_response": raw, "prediction": prediction,
                "score": score_prediction(task, prediction, evidence),
                "generation_seconds": duration,
            }
            rows.append(row)
            with predictions_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
            print(f"baseline {args.split} {len(rows)}/{total} {arm} {task['task_id']} {duration:.2f}s", flush=True)
    summary = {
        "schema": "ai-energy-hf-baseline/v1", "created_at": datetime.now(timezone.utc).isoformat(),
        "split": args.split, "tasks": len(tasks), "predictions": len(rows),
        "model_id": model_config["model_id"], "revision": model_config["revision"],
        "generation": {"do_sample": False, "max_new_tokens": max_new_tokens,
                       "enable_thinking": False},
        "metrics": aggregate(rows),
        "metrics_by_category": {
            category: aggregate([row for row in rows if row["category"] == category])
            for category in sorted({row["category"] for row in rows})
        },
        "hpp_hydrology_subset": aggregate([
            row for row in rows
            if row.get("task_family") in {"hpp_hydrology_closure", "hpp_topology", "linked_station_temporal_coverage"}
        ]),
    }
    (args.output / f"summary_{args.split}.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
