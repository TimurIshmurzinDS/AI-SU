"""Load the pinned Qwen3 model in 4-bit, run forward/generation, attach LoRA."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import torch
from peft import LoraConfig, get_peft_model, prepare_model_for_kbit_training
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.qlora_data import training_sequence  # noqa: E402

DEFAULT_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"
DEFAULT_OUTPUT = ROOT / "research/experiments/v0.2.1/model_load_smoke.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    args = parser.parse_args()
    config = json.loads(args.config.read_text(encoding="utf-8"))
    model_cfg, quant_cfg, lora_cfg = config["model"], config["quantization"], config["lora"]
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA_REQUIRED")
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    started = time.perf_counter()
    tokenizer = AutoTokenizer.from_pretrained(
        model_cfg["base_model"], revision=model_cfg["tokenizer_revision"],
        cache_dir=args.cache_dir, trust_remote_code=model_cfg["trust_remote_code"],
    )
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token
    quantization = BitsAndBytesConfig(
        load_in_4bit=quant_cfg["load_in_4bit"],
        bnb_4bit_quant_type=quant_cfg["bnb_4bit_quant_type"],
        bnb_4bit_use_double_quant=quant_cfg["bnb_4bit_use_double_quant"],
        bnb_4bit_compute_dtype=torch.bfloat16,
    )
    model = AutoModelForCausalLM.from_pretrained(
        model_cfg["base_model"], revision=model_cfg["revision"],
        cache_dir=args.cache_dir, quantization_config=quantization,
        torch_dtype=torch.bfloat16, device_map={"": 0},
        attn_implementation=model_cfg["attn_implementation"],
        trust_remote_code=model_cfg["trust_remote_code"], low_cpu_mem_usage=True,
    )
    row = json.loads((ROOT / config["dataset"]["train"]).read_text(encoding="utf-8").splitlines()[0])
    sequence = training_sequence(tokenizer, row["messages"])
    input_ids = torch.tensor([sequence["input_ids"]], device="cuda")
    attention_mask = torch.ones_like(input_ids)
    with torch.inference_mode():
        output = model(input_ids=input_ids, attention_mask=attention_mask)
        generated = model.generate(
            input_ids=input_ids[:, : min(input_ids.shape[1], 192)],
            attention_mask=attention_mask[:, : min(input_ids.shape[1], 192)],
            max_new_tokens=8, do_sample=False, pad_token_id=tokenizer.pad_token_id,
        )
    finite_logits = bool(torch.isfinite(output.logits[:, -1, :]).all().item())
    model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
    model = get_peft_model(model, LoraConfig(
        r=lora_cfg["r"], lora_alpha=lora_cfg["lora_alpha"],
        lora_dropout=lora_cfg["lora_dropout"], bias=lora_cfg["bias"],
        task_type=lora_cfg["task_type"], target_modules=lora_cfg["target_modules"],
    ))
    trainable, total = model.get_nb_trainable_parameters()
    payload = {
        "schema": "ai-energy-4bit-smoke/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "passed": finite_logits and trainable > 0,
        "config_sha256": sha(args.config),
        "model_id": model_cfg["base_model"],
        "revision": model_cfg["revision"],
        "quantization": quant_cfg,
        "input_tokens": input_ids.shape[1],
        "generated_tokens": generated.shape[1] - min(input_ids.shape[1], 192),
        "finite_logits": finite_logits,
        "lora_trainable_parameters": trainable,
        "total_parameters_visible": total,
        "trainable_percentage": 100.0 * trainable / total,
        "gpu": torch.cuda.get_device_name(0),
        "vram_allocated_bytes": torch.cuda.memory_allocated(),
        "vram_peak_bytes": torch.cuda.max_memory_allocated(),
        "duration_seconds": time.perf_counter() - started,
        "software": {
            "python": platform.python_version(), "torch": torch.__version__,
            "cuda": torch.version.cuda,
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
