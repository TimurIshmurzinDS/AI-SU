"""Read-only structural generation diagnostics for the v0.2.2 A/B failures.

The script only uses the TRAIN-excluded internal calibration split.  It does not
read DEV or FINAL TEST, and it does not modify the frozen generation evaluator.
Run one model variant per process so the 12 GB GPU is released between variants.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
import torch.nn.functional as F
from peft import PeftModel
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from research.hf_baseline_eval import parse_json  # noqa: E402
from research.v022_response_contract import KEYS, parse_response  # noqa: E402


CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.2.json"
MODEL_CONFIG = ROOT / "research/configs/baseline_evaluation_v0.2.1.json"
SPLIT = ROOT / "research/training/v0.2.2/comparison/internal_calibration_split.json"
CALIBRATION_ROOT = ROOT / "research/runs/calibration-v0.2.2"
ADAPTERS = {
    "a": ROOT / "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-a-ordinary-100/checkpoint-100",
    "b": ROOT / "research/checkpoints/qwen3-8b-qlora-v0.2.2/comparison-b-balanced-100/checkpoint-100",
}


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def select_examples() -> tuple[list[str], dict[str, Any]]:
    rows_a = load_jsonl(
        CALIBRATION_ROOT / "comparison-a-ordinary-100/raw_predictions_internal_calibration.jsonl"
    )
    rows_b = load_jsonl(
        CALIBRATION_ROOT / "comparison-b-balanced-100/raw_predictions_internal_calibration.jsonl"
    )
    by_a = {row["example_id"]: row for row in rows_a}
    by_b = {row["example_id"]: row for row in rows_b}
    if set(by_a) != set(by_b):
        raise RuntimeError("CALIBRATION_A_B_ID_MISMATCH")
    truncated = {
        example_id
        for example_id in by_a
        if by_a[example_id]["truncated_json"] or by_b[example_id]["truncated_json"]
    }
    shared_invalid = {
        example_id
        for example_id in by_a
        if not by_a[example_id]["strict_schema_valid"]
        and not by_b[example_id]["strict_schema_valid"]
    }
    ordered = [
        row["example_id"]
        for row in rows_a
        if row["example_id"] in truncated | shared_invalid
    ]
    selection = {
        "policy": "ALL_A_OR_B_TRUNCATIONS_PLUS_ALL_SHARED_STRICT_SCHEMA_FAILURES",
        "truncated_union": sorted(truncated),
        "shared_strict_schema_failures": sorted(shared_invalid),
        "selected_example_ids": ordered,
        "selected_ids_sha256": sha256_bytes(
            json.dumps(ordered, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        ),
    }
    return ordered, selection


def strict_result(raw: str) -> tuple[dict[str, Any] | None, str | None]:
    try:
        return parse_response(raw), None
    except (ValueError, json.JSONDecodeError) as exc:
        return None, f"{type(exc).__name__}:{exc}"


def target_nll(
    model: Any,
    prompt_ids: torch.Tensor,
    tokenizer: Any,
    text: str,
    include_positions: bool,
) -> dict[str, Any]:
    encoded = tokenizer(
        text,
        add_special_tokens=False,
        return_offsets_mapping=include_positions,
    )
    target_ids = list(encoded["input_ids"]) + [tokenizer.eos_token_id]
    target = torch.tensor([target_ids], dtype=torch.long, device=prompt_ids.device)
    full = torch.cat([prompt_ids, target], dim=1)
    with torch.inference_mode():
        logits = model(input_ids=full, attention_mask=torch.ones_like(full)).logits
    start = prompt_ids.shape[1] - 1
    prediction_logits = logits[:, start:start + len(target_ids), :].float()
    losses = F.cross_entropy(
        prediction_logits.reshape(-1, prediction_logits.shape[-1]),
        target.reshape(-1),
        reduction="none",
    ).detach().cpu().tolist()
    del logits, prediction_logits, full, target
    result: dict[str, Any] = {
        "text": text,
        "token_ids": target_ids,
        "tokens": tokenizer.convert_ids_to_tokens(target_ids),
        "token_nll": losses,
        "mean_token_nll": sum(losses) / len(losses),
        "sequence_nll_sum": sum(losses),
        "eos_nll": losses[-1],
    }
    if not include_positions:
        return result

    offsets = list(encoded["offset_mapping"])
    spans = {
        "opening_brace": (0, 1),
        **{
            key: (text.index(f'"{key}"'), text.index(f'"{key}"') + len(key) + 2)
            for key in KEYS
        },
        "closing_brace": (text.rfind("}"), text.rfind("}") + 1),
    }
    position_nll: dict[str, Any] = {}
    for name, (left, right) in spans.items():
        indices = [
            index
            for index, (token_left, token_right) in enumerate(offsets)
            if token_right > left and token_left < right
        ]
        values = [losses[index] for index in indices]
        position_nll[name] = {
            "token_indices": indices,
            "token_ids": [target_ids[index] for index in indices],
            "mean_nll": sum(values) / len(values),
        }
    position_nll["eos"] = {
        "token_indices": [len(target_ids) - 1],
        "token_ids": [target_ids[-1]],
        "mean_nll": losses[-1],
    }
    result["position_nll"] = position_nll
    return result


def generate(
    model: Any,
    tokenizer: Any,
    prompt_ids: torch.Tensor,
    max_new_tokens: int,
    prefix_ids: list[int] | None = None,
) -> dict[str, Any]:
    prefix_ids = list(prefix_ids or [])
    if prefix_ids:
        prefix = torch.tensor([prefix_ids], dtype=torch.long, device=prompt_ids.device)
        input_ids = torch.cat([prompt_ids, prefix], dim=1)
    else:
        input_ids = prompt_ids
    remaining = max_new_tokens - len(prefix_ids)
    with torch.inference_mode():
        generated = model.generate(
            input_ids=input_ids,
            attention_mask=torch.ones_like(input_ids),
            max_new_tokens=remaining,
            do_sample=False,
            pad_token_id=tokenizer.pad_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )
    new_ids = generated[0, input_ids.shape[1]:].tolist()
    continuation_ids = prefix_ids + new_ids
    raw = tokenizer.decode(continuation_ids, skip_special_tokens=True).strip()
    strict, error = strict_result(raw)
    return {
        "continuation_token_ids": continuation_ids,
        "raw_response": raw,
        "parsed_prediction": parse_json(raw),
        "strict_prediction": strict,
        "strict_schema_error": error,
        "strict_schema_valid": strict is not None,
        "reached_max_new_tokens": len(continuation_ids) >= max_new_tokens,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--variant", choices=("base", "a", "b"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()

    config = load_json(CONFIG)
    model_config = load_json(MODEL_CONFIG)["model"]
    split = load_json(SPLIT)
    train_rows = load_jsonl(ROOT / config["dataset"]["train"])
    calibration_tasks = [train_rows[index] for index in split["calibration_indices"]]
    selected_ids, selection = select_examples()
    by_id = {row["example_id"]: row for row in calibration_tasks}
    tasks = [by_id[example_id] for example_id in selected_ids]

    tokenizer = AutoTokenizer.from_pretrained(
        model_config["model_id"],
        revision=model_config["tokenizer_revision"],
        cache_dir=args.cache_dir,
        local_files_only=True,
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    brace_ids = tokenizer.encode("{", add_special_tokens=False)
    bracket_ids = tokenizer.encode("[", add_special_tokens=False)
    if len(brace_ids) != 1 or len(bracket_ids) != 1:
        raise RuntimeError(f"BOUNDARY_NOT_SINGLE_TOKEN:{brace_ids}:{bracket_ids}")

    quant = config["quantization"]
    base = AutoModelForCausalLM.from_pretrained(
        model_config["model_id"],
        revision=model_config["revision"],
        cache_dir=args.cache_dir,
        local_files_only=True,
        quantization_config=BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_quant_type=quant["bnb_4bit_quant_type"],
            bnb_4bit_use_double_quant=quant["bnb_4bit_use_double_quant"],
            bnb_4bit_compute_dtype=torch.bfloat16,
        ),
        dtype=torch.bfloat16,
        device_map={"": 0},
        attn_implementation="sdpa",
    )
    if args.variant == "base":
        model = base
        adapter = None
    else:
        adapter = ADAPTERS[args.variant]
        model = PeftModel.from_pretrained(base, adapter, is_trainable=False)
    model.eval()

    results = []
    for number, task in enumerate(tasks, start=1):
        messages = task["messages"][:-1]
        prompt_ids = tokenizer.apply_chat_template(
            messages,
            tokenize=True,
            add_generation_prompt=True,
            enable_thinking=False,
            return_tensors="pt",
        ).to("cuda")
        expected_text = task["messages"][-1]["content"]
        if json.loads(expected_text) != task["response"]:
            raise RuntimeError(f"TARGET_RESPONSE_MISMATCH:{task['example_id']}")
        tools_only = json.dumps(
            task["response"]["tools"], ensure_ascii=False, separators=(",", ":")
        )
        object_prefix_ids = tokenizer.encode(expected_text, add_special_tokens=False)
        array_prefix_ids = tokenizer.encode(tools_only, add_special_tokens=False)
        object_token = object_prefix_ids[0]
        array_token = array_prefix_ids[0]
        with torch.inference_mode():
            first_logits = model(
                input_ids=prompt_ids,
                attention_mask=torch.ones_like(prompt_ids),
            ).logits[0, -1].float()
            first_probs = torch.softmax(first_logits, dim=-1)
        result = {
            "example_id": task["example_id"],
            "domain": task["domain"],
            "task_family": task["task_family"],
            "expected_decision": task["response"]["decision"],
            "expected_tools": task["response"]["tools"],
            "prompt_tokens": int(prompt_ids.shape[1]),
            "first_token_preference": {
                "object_start_token_id": object_token,
                "array_start_token_id": array_token,
                "object_start_token": tokenizer.convert_ids_to_tokens(object_token),
                "array_start_token": tokenizer.convert_ids_to_tokens(array_token),
                "single_brace_token_id": brace_ids[0],
                "single_bracket_token_id": bracket_ids[0],
                "object_start_logit": float(first_logits[object_token].item()),
                "array_start_logit": float(first_logits[array_token].item()),
                "object_minus_array_logit": float(
                    (first_logits[object_token] - first_logits[array_token]).item()
                ),
                "object_start_probability": float(first_probs[object_token].item()),
                "array_start_probability": float(first_probs[array_token].item()),
            },
            "teacher_forcing": {
                "correct_six_key_target": target_nll(
                    model, prompt_ids, tokenizer, expected_text, include_positions=True
                ),
                "tools_only_fragment": target_nll(
                    model, prompt_ids, tokenizer, tools_only, include_positions=False
                ),
            },
            "unforced_generation": generate(
                model, tokenizer, prompt_ids, int(model_config["max_new_tokens"])
            ),
            "forced_object_start_generation": generate(
                model,
                tokenizer,
                prompt_ids,
                int(model_config["max_new_tokens"]),
                prefix_ids=brace_ids,
            ),
        }
        results.append(result)
        print(f"structural {args.variant} {number}/{len(tasks)} {task['example_id']}", flush=True)

    artifact = {
        "schema": "ai-energy-v022-structural-generation-diagnostic/v2",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "variant": args.variant,
        "diagnostic_only": True,
        "dev_used": False,
        "final_test_read_or_used": False,
        "config_sha256": sha256_file(CONFIG),
        "split_sha256": sha256_file(SPLIT),
        "model_id": model_config["model_id"],
        "model_revision": model_config["revision"],
        "tokenizer_revision": model_config["tokenizer_revision"],
        "adapter": str(adapter.relative_to(ROOT)).replace("\\", "/") if adapter else None,
        "adapter_model_sha256": (
            sha256_file(adapter / "adapter_model.safetensors") if adapter else None
        ),
        "generation": {
            "do_sample": False,
            "max_new_tokens": int(model_config["max_new_tokens"]),
            "enable_thinking": False,
            "eos_token_id": tokenizer.eos_token_id,
            "pad_token_id": tokenizer.pad_token_id,
        },
        "selection": selection,
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "output": str(args.output),
        "variant": args.variant,
        "examples": len(results),
        "dev_used": False,
        "final_test_read_or_used": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
