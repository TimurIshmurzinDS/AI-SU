"""Evaluate a v0.2.3 deterministic-envelope adapter on frozen D/E arms.

The benchmark, retrieval, evidence budget and scorer remain the frozen v0.2.1
contract.  Only the model-facing response is the v0.2.3 four-key semantic
contract; opaque fields are reconstructed by the deterministic envelope before
the unchanged scorer sees the prediction.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
import re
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

from backend.agent_hub.deterministic_envelope import (  # noqa: E402
    assemble_external_response,
    build_aliases,
    replace_known_ids,
)
from research.baseline_eval import _evidence_corpus, _structured_retrieval  # noqa: E402
from research.evaluation import bound_evidence, score_prediction  # noqa: E402
from research.hf_baseline_eval import aggregate, read_jsonl  # noqa: E402
from research.v023_response_contract import parse_internal_response  # noqa: E402


ARMS = ("D_QLORA_NO_EVIDENCE", "E_QLORA_EVIDENCE_PIPELINE")
EVALUATION_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
TRAINING_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.3.json"
BENCHMARKS = {
    "dev": ROOT / "research/benchmarks/v0.2.1/system_bench_dev.jsonl",
    "test": ROOT / "research/benchmarks/v0.2.1/system_bench_test.jsonl",
}
SNAPSHOT = ROOT / "research/snapshots/v0.2/manifest.json"
EVALUATION_CONTRACT_COMMIT = "e832848f6352935fd8d9dea5ba2184c5acfe443d"
ENTITY_RE = re.compile(r"\bent_[0-9a-f]{16,}\b", re.I)


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resolver_ids(task: dict[str, Any]) -> list[str]:
    values: list[str] = []
    for value in ENTITY_RE.findall(str(task.get("query") or "")):
        if value not in values:
            values.append(value)
    for value in (task.get("group") or {}).values():
        text = str(value)
        if ENTITY_RE.fullmatch(text) and text not in values:
            values.append(text)
    return values


def prompt(
    task: dict[str, Any], arm: str, evidence: list[dict[str, Any]]
) -> tuple[list[dict[str, str]], tuple[Any, ...], list[str]]:
    aliases = build_aliases(evidence)
    resolved = resolver_ids(task)
    entity_aliases = {value: f"ENTITY_{index}" for index, value in enumerate(resolved, 1)}
    question = replace_known_ids(str(task["query"]), aliases, entity_aliases)
    blocks = []
    for alias in aliases:
        content = replace_known_ids(alias.content, aliases, entity_aliases)
        blocks.append(f"[{alias.alias}] stores={','.join(alias.stores)}\n{content}")
    context = "\n\n".join(blocks) or "[none supplied]"
    messages = [
        {"role": "system", "content": (
            "You are the AI-For-Energy planner/synthesizer for the Ile-Balkhash frozen evidence snapshot. "
            "Return one JSON object only and no chain-of-thought. Use only supplied evidence. Never infer "
            "identity from proximity/name similarity and never treat missing values as zero. Decisions are "
            "SATISFIED, INSUFFICIENT, CONFLICTING, NOT_APPLICABLE. Each factual claim must select only "
            "supplied short evidence aliases."
        )},
        {"role": "user", "content": (
            f"Question: {question}\nEvidence mode: {arm}\nEvidence:\n{context}\n"
            "Return exactly four keys: decision, answer, evidence_refs, unsupported_claims. "
            "evidence_refs may contain only supplied E aliases. answer <=35 words. "
            "Do not emit canonical IDs, evidence IDs, asset IDs, UUIDs, hashes, tools, stores, "
            "citations, provenance IDs, or hidden reasoning."
        )},
    ]
    return messages, aliases, resolved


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
    benchmark = BENCHMARKS[args.split]
    tasks = read_jsonl(benchmark)
    snapshot = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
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
    quant = training["quantization"]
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
    total = len(tasks) * len(ARMS)
    max_new_tokens = int(training["tokenization"]["max_target_tokens"])

    for task in tasks:
        for arm in ARMS:
            if (task["task_id"], arm) in completed:
                continue
            evidence = [] if arm == ARMS[0] else _structured_retrieval(task, corpus)
            evidence = bound_evidence(
                evidence, tokenizer, int(model_config["evidence_token_budget"])
            )
            messages, aliases, resolved = prompt(task, arm, evidence)
            input_ids = tokenizer.apply_chat_template(
                messages, tokenize=True, add_generation_prompt=True,
                enable_thinking=False, return_tensors="pt",
            ).to("cuda")
            if input_ids.shape[1] > int(model_config["max_input_tokens"]):
                raise RuntimeError(
                    f"prompt exceeds frozen limit for {task['task_id']} {arm}: "
                    f"{input_ids.shape[1]}"
                )
            started = time.perf_counter()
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
            parse_error = None
            envelope_error = None
            try:
                internal = parse_internal_response(raw)
                envelope = assemble_external_response(
                    internal, aliases, resolver_entity_ids=resolved
                )
                prediction = envelope.response
                violations = list(envelope.violations)
            except (ValueError, json.JSONDecodeError) as exc:
                internal = {}
                prediction = {
                    "decision": "INSUFFICIENT", "answer": raw, "citations": [],
                    "tools": [], "resolved_entity_ids": resolved,
                    "unsupported_claims": ["INVALID_INTERNAL_MODEL_OUTPUT"],
                }
                violations = []
                parse_error = f"{type(exc).__name__}:{exc}"
                envelope_error = parse_error
            row: dict[str, Any] = {
                "task_id": task["task_id"], "category": task["category"],
                "task_family": (task.get("group") or {}).get("task_family", "unspecified"),
                "query": task["query"], "expected": task.get("expected") or {},
                "required_stores": task.get("required_stores") or [],
                "evaluation_split": args.split, "arm": arm,
                "model_id": model_config["model_id"], "revision": model_config["revision"],
                "adapter": args.adapter.as_posix(), "input_tokens": int(input_ids.shape[1]),
                "continuation_token_ids": continuation.tolist(),
                "retrieved_evidence_ids": [item["evidence_id"] for item in evidence],
                "evidence": evidence, "evidence_aliases": [item.prompt_view() for item in aliases],
                "raw_response": raw, "internal_prediction": internal,
                "prediction": prediction, "alias_violations": violations,
                "parse_error": parse_error, "envelope_error": envelope_error,
                "score": score_prediction(task, prediction, evidence),
                "generation_seconds": time.perf_counter() - started,
            }
            rows.append(row)
            with predictions_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(
                f"v023 {args.split.upper()} {len(rows)}/{total} {arm} {task['task_id']}",
                flush=True,
            )

    summary = {
        "schema": "ai-energy-v023-finetuned-evaluation/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "split": args.split, "final_test_used": args.split == "test",
        "tasks": len(tasks), "predictions": len(rows), "adapter": args.adapter.as_posix(),
        "model_id": model_config["model_id"], "revision": model_config["revision"],
        "evaluation_contract_commit": EVALUATION_CONTRACT_COMMIT,
        "evaluation_config_sha256": file_sha(EVALUATION_CONFIG),
        "benchmark_sha256": file_sha(benchmark),
        "response_contract_sha256": training["response_contract"]["sha256"],
        "metrics": aggregate(rows),
        "format_diagnostics": {
            "parse_errors": sum(row["parse_error"] is not None for row in rows),
            "envelope_errors": sum(row["envelope_error"] is not None for row in rows),
            "alias_violations": sum(len(row["alias_violations"]) for row in rows),
        },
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
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
