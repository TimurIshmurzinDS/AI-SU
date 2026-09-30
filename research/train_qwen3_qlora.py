"""Reproducible single-GPU QLoRA runner for the frozen AI-For-Energy SFT set."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")
import platform
import random
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import torch
from peft import LoraConfig, PeftModel, get_peft_model, prepare_model_for_kbit_training
from torch.utils.data import Dataset, Sampler, WeightedRandomSampler
from transformers import (
    AutoModelForCausalLM,
    AutoTokenizer,
    BitsAndBytesConfig,
    Trainer,
    TrainerCallback,
    TrainingArguments,
    set_seed,
)

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from research.qlora_data import training_sequence  # noqa: E402
from research.fixed_sample_plan import load_fixed_sample_plan  # noqa: E402


DEFAULT_CONFIG = ROOT / "research/configs/qlora_qwen3_8b_rtx5070_12gb_v0.2.1.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def git_commit() -> str:
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def row_sampling_weight(row: dict[str, Any], policy: dict[str, Any] | None) -> float:
    if not policy or not policy.get("enabled"):
        return 1.0
    weight = float((policy.get("domain_weights") or {}).get(row.get("domain"), 1.0))
    user_prompt = str(row.get("messages", [{}, {}])[1].get("content") or "")
    if "Evidence mode: E_QLORA_EVIDENCE_PIPELINE" in user_prompt:
        weight *= float(policy.get("evidence_mode_e_multiplier", 1.0))
    if weight <= 0:
        raise ValueError(f"INVALID_SAMPLING_WEIGHT:{row.get('example_id')}:{weight}")
    return weight


class TokenizedDataset(Dataset):
    def __init__(self, rows: list[dict[str, Any]], tokenizer: Any, max_length: int,
                 sampling_policy: dict[str, Any] | None = None):
        self.examples = []
        self.weights = []
        for row in rows:
            sequence = training_sequence(tokenizer, row["messages"])
            if len(sequence["input_ids"]) > max_length:
                raise ValueError(f"UNEXPECTED_TRUNCATION_REQUIRED:{row.get('task_type')}")
            self.examples.append(sequence)
            self.weights.append(row_sampling_weight(row, sampling_policy))

    def __len__(self) -> int:
        return len(self.examples)

    def __getitem__(self, index: int) -> dict[str, list[int]]:
        return self.examples[index]


class AssistantOnlyCollator:
    def __init__(self, pad_token_id: int):
        self.pad_token_id = pad_token_id

    def __call__(self, examples: list[dict[str, list[int]]]) -> dict[str, torch.Tensor]:
        width = max(len(row["input_ids"]) for row in examples)
        result = {"input_ids": [], "attention_mask": [], "labels": []}
        for row in examples:
            padding = width - len(row["input_ids"])
            result["input_ids"].append(row["input_ids"] + [self.pad_token_id] * padding)
            result["attention_mask"].append(row["attention_mask"] + [0] * padding)
            result["labels"].append(row["labels"] + [-100] * padding)
        return {key: torch.tensor(value, dtype=torch.long) for key, value in result.items()}


class StopAtStepCallback(TrainerCallback):
    """Stop a process at a chunk boundary without changing scheduler horizon."""
    def __init__(self, stop_at_step: int):
        self.stop_at_step = stop_at_step

    def on_step_end(self, args, state, control, **kwargs):
        if state.global_step >= self.stop_at_step:
            control.should_save = True
            control.should_training_stop = True
        return control


class FixedPlanTelemetryCallback(TrainerCallback):
    """Persist loss/runtime telemetry joined to the immutable sample-plan row."""

    def __init__(self, plan_path: Path, output_path: Path):
        self.plan_rows = {
            int(row["optimizer_step"]): row for row in read_jsonl(plan_path)
        }
        self.output_path = output_path
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        existing = read_jsonl(output_path) if output_path.is_file() else []
        self.logged_steps = {int(row["optimizer_step"]) for row in existing}

    def on_log(self, args, state, control, logs=None, **kwargs):
        logs = dict(logs or {})
        step = int(state.global_step)
        if "loss" not in logs or step in self.logged_steps:
            return control
        plan = self.plan_rows.get(step)
        if plan is None:
            raise RuntimeError(f"MISSING_FIXED_PLAN_TELEMETRY_STEP:{step}")
        row = {
            "schema": "ai-energy-fixed-plan-step-telemetry/v1",
            "logged_at": utc_now(),
            "optimizer_step": step,
            "loss": logs.get("loss"),
            "grad_norm": logs.get("grad_norm"),
            "learning_rate": logs.get("learning_rate"),
            "epoch": logs.get("epoch"),
            "cuda_memory_allocated_bytes": (
                int(torch.cuda.memory_allocated()) if torch.cuda.is_available() else None
            ),
            "cuda_max_memory_allocated_bytes": (
                int(torch.cuda.max_memory_allocated()) if torch.cuda.is_available() else None
            ),
            "sample_plan": {
                key: plan[key] for key in (
                    "sampler", "micro_sample_start", "micro_sample_end_exclusive",
                    "dataset_indices", "example_ids", "domains", "task_families",
                    "decisions", "exact_target_signatures", "normalized_target_signatures",
                    "structural_signatures", "tools_patterns",
                )
            },
        }
        with self.output_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.logged_steps.add(step)
        return control


class DeterministicWeightedTrainer(Trainer):
    """Seed-pinned replacement sampler that is reproducible across resumes."""

    def _get_train_sampler(self, train_dataset: Dataset | None = None):
        dataset = train_dataset if train_dataset is not None else self.train_dataset
        if dataset is None or not hasattr(dataset, "weights"):
            return super()._get_train_sampler(train_dataset)
        generator = torch.Generator()
        generator.manual_seed(int(self.args.data_seed if self.args.data_seed is not None else self.args.seed))
        return WeightedRandomSampler(
            torch.as_tensor(dataset.weights, dtype=torch.double),
            num_samples=len(dataset), replacement=True, generator=generator,
        )


class FixedIndexSampler(Sampler[int]):
    """Yield an immutable, precomputed index trajectory in recorded order."""

    def __init__(self, indices: list[int]):
        self.indices = tuple(indices)

    def __iter__(self):
        return iter(self.indices)

    def __len__(self) -> int:
        return len(self.indices)


class FixedPlanTrainer(Trainer):
    """Trainer whose sample order is supplied by an immutable JSONL plan."""

    fixed_sample_indices: list[int]

    def _get_train_sampler(self, train_dataset: Dataset | None = None):
        if not getattr(self, "fixed_sample_indices", None):
            raise ValueError("FIXED_SAMPLE_INDICES_NOT_CONFIGURED")
        return FixedIndexSampler(self.fixed_sample_indices)


def latest_checkpoint(output_dir: Path) -> Path | None:
    checkpoints = []
    for path in output_dir.glob("checkpoint-*"):
        try:
            checkpoints.append((int(path.name.rsplit("-", 1)[1]), path))
        except ValueError:
            continue
    return max(checkpoints, default=(0, None))[1]


def versions() -> dict[str, Any]:
    import accelerate
    import bitsandbytes
    import peft
    import transformers
    import trl
    return {
        "python": platform.python_version(), "torch": torch.__version__,
        "cuda": torch.version.cuda, "transformers": transformers.__version__,
        "peft": peft.__version__, "trl": trl.__version__,
        "accelerate": accelerate.__version__, "bitsandbytes": bitsandbytes.__version__,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--cache-dir", type=Path, default=ROOT / "research/model-cache")
    parser.add_argument("--max-steps", type=int, default=-1)
    parser.add_argument("--save-steps", type=int)
    parser.add_argument("--eval-steps", type=int)
    parser.add_argument("--resume", choices=("none", "auto"), default="none")
    parser.add_argument("--run-kind", choices=("smoke", "full"), default="full")
    parser.add_argument("--stop-at-step", type=int)
    parser.add_argument(
        "--initial-adapter", type=Path,
        help="Initialize trainable LoRA weights from an adapter, with a fresh optimizer/scheduler.",
    )
    parser.add_argument(
        "--sample-plan", type=Path,
        help="Immutable JSONL sample plan. Takes precedence over config sampling weights.",
    )
    args = parser.parse_args()
    config_path = args.config.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    output_dir = (args.output_dir or ROOT / config["outputs"]["checkpoint_directory"]).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = output_dir / "run_manifest.json"
    prior = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    sessions = list(prior.get("sessions") or [])
    resume_checkpoint = latest_checkpoint(output_dir) if args.resume == "auto" else None
    session = {
        "started_at": utc_now(), "status": "RUNNING", "run_kind": args.run_kind,
        "requested_max_steps": args.max_steps,
        "resume_checkpoint": str(resume_checkpoint) if resume_checkpoint else None,
    }
    sessions.append(session)
    manifest = {
        "schema": "ai-energy-qlora-run/v1", "status": "RUNNING",
        "snapshot_id": config["snapshot_id"],
        "config": (
            config_path.relative_to(ROOT).as_posix()
            if config_path.is_relative_to(ROOT) else config_path.as_posix()
        ),
        "config_sha256": sha(config_path), "dataset_manifest_sha256": config["dataset"]["manifest_sha256"],
        "benchmark_manifest_sha256": config["benchmark"].get("manifest_sha256"),
        "base_model": config["model"]["base_model"], "model_revision": config["model"]["revision"],
        "tokenizer_revision": config["model"]["tokenizer_revision"],
        "git_commit": git_commit(), "seed": config["training"]["seed"],
        "hardware": {}, "software": versions(), "sessions": sessions,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    started = time.perf_counter()
    try:
        if not torch.cuda.is_available():
            raise RuntimeError("CUDA_REQUIRED")
        seed = int(config["training"]["seed"])
        random.seed(seed)
        np.random.seed(seed)
        set_seed(seed, deterministic=True)
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        tokenizer = AutoTokenizer.from_pretrained(
            config["model"]["base_model"], revision=config["model"]["tokenizer_revision"],
            cache_dir=args.cache_dir, trust_remote_code=config["model"]["trust_remote_code"],
        )
        if tokenizer.pad_token_id is None:
            tokenizer.pad_token = tokenizer.eos_token
        quant = config["quantization"]
        model = AutoModelForCausalLM.from_pretrained(
            config["model"]["base_model"], revision=config["model"]["revision"],
            cache_dir=args.cache_dir,
            quantization_config=BitsAndBytesConfig(
                load_in_4bit=quant["load_in_4bit"],
                bnb_4bit_quant_type=quant["bnb_4bit_quant_type"],
                bnb_4bit_use_double_quant=quant["bnb_4bit_use_double_quant"],
                bnb_4bit_compute_dtype=torch.bfloat16,
            ),
            dtype=torch.bfloat16, device_map={"": 0},
            attn_implementation=config["model"]["attn_implementation"],
            trust_remote_code=config["model"]["trust_remote_code"], low_cpu_mem_usage=True,
        )
        model.config.use_cache = False
        model = prepare_model_for_kbit_training(model, use_gradient_checkpointing=True)
        lora = config["lora"]
        if args.initial_adapter:
            model = PeftModel.from_pretrained(
                model, args.initial_adapter.resolve(), is_trainable=True,
            )
            manifest["initial_adapter"] = (
                args.initial_adapter.resolve().relative_to(ROOT).as_posix()
                if args.initial_adapter.resolve().is_relative_to(ROOT)
                else args.initial_adapter.resolve().as_posix()
            )
            manifest["initial_adapter_sha256"] = sha(
                args.initial_adapter.resolve() / "adapter_model.safetensors"
            )
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        else:
            model = get_peft_model(model, LoraConfig(
                r=lora["r"], lora_alpha=lora["lora_alpha"], lora_dropout=lora["lora_dropout"],
                bias=lora["bias"], task_type=lora["task_type"], target_modules=lora["target_modules"],
            ))
        max_length = int(config["tokenization"]["max_sequence_length"])
        sampling_policy = config.get("sampling") or {}
        train_rows = read_jsonl(ROOT / config["dataset"]["train"])
        train_set = TokenizedDataset(train_rows, tokenizer, max_length, sampling_policy)
        eval_set = TokenizedDataset(read_jsonl(ROOT / config["dataset"]["validation"]), tokenizer, max_length)
        training = config["training"]
        gradient_accumulation_steps = int(training["gradient_accumulation_steps"])
        fixed_indices = None
        fixed_plan_metadata = None
        if args.sample_plan:
            sample_plan_path = args.sample_plan.resolve()
            fixed_indices, fixed_plan_metadata = load_fixed_sample_plan(
                sample_plan_path,
                dataset_size=len(train_rows),
                expected_micro_samples_per_step=gradient_accumulation_steps,
                dataset_example_ids=[row["example_id"] for row in train_rows],
            )
            if args.max_steps > 0 and args.max_steps > fixed_plan_metadata["optimizer_steps"]:
                raise ValueError(
                    f"MAX_STEPS_EXCEEDS_FIXED_PLAN:{args.max_steps}:"
                    f"{fixed_plan_metadata['optimizer_steps']}"
                )
            fixed_plan_metadata["path"] = (
                sample_plan_path.relative_to(ROOT).as_posix()
                if sample_plan_path.is_relative_to(ROOT) else sample_plan_path.as_posix()
            )
            resume_global_step = (
                int(resume_checkpoint.name.rsplit("-", 1)[1]) if resume_checkpoint else 0
            )
            resume_offset = resume_global_step * gradient_accumulation_steps
            fixed_plan_metadata["resume"] = {
                "checkpoint_global_step": resume_global_step,
                "next_optimizer_step": resume_global_step + 1,
                "consumed_micro_samples": resume_offset,
                "remaining_micro_samples": len(fixed_indices) - resume_offset,
                "next_dataset_indices": fixed_indices[
                    resume_offset:resume_offset + gradient_accumulation_steps
                ],
            }
            if resume_offset > len(fixed_indices):
                raise ValueError(f"RESUME_PAST_FIXED_PLAN:{resume_offset}:{len(fixed_indices)}")
            manifest["fixed_sample_plan"] = fixed_plan_metadata
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        save_steps = args.save_steps or int(training["save_steps"])
        eval_steps = args.eval_steps or int(training["eval_steps"])
        train_args = TrainingArguments(
            output_dir=str(output_dir), overwrite_output_dir=False,
            num_train_epochs=float(training["num_train_epochs"]), max_steps=args.max_steps,
            per_device_train_batch_size=int(training["per_device_train_batch_size"]),
            per_device_eval_batch_size=int(training["per_device_eval_batch_size"]),
            gradient_accumulation_steps=gradient_accumulation_steps,
            gradient_checkpointing=bool(training["gradient_checkpointing"]),
            gradient_checkpointing_kwargs={"use_reentrant": False},
            learning_rate=float(training["learning_rate"]),
            lr_scheduler_type=training["lr_scheduler_type"], warmup_ratio=float(training["warmup_ratio"]),
            weight_decay=float(training["weight_decay"]), max_grad_norm=float(training["max_grad_norm"]),
            optim=training["optim"], bf16=bool(training["bf16"]), fp16=bool(training["fp16"]),
            eval_strategy="steps", eval_steps=eval_steps,
            save_strategy="steps", save_steps=save_steps,
            save_total_limit=int(training["save_total_limit"]),
            logging_strategy="steps", logging_steps=1, report_to=[],
            torch_empty_cache_steps=(int(training["torch_empty_cache_steps"])
                                     if training.get("torch_empty_cache_steps") else None),
            seed=seed, data_seed=seed, full_determinism=True,
            remove_unused_columns=False, dataloader_pin_memory=False,
            load_best_model_at_end=False, save_safetensors=True,
        )
        if fixed_indices is not None:
            trainer_class = FixedPlanTrainer
        elif sampling_policy.get("enabled"):
            trainer_class = DeterministicWeightedTrainer
        else:
            trainer_class = Trainer
        callbacks: list[TrainerCallback] = []
        if args.stop_at_step:
            callbacks.append(StopAtStepCallback(args.stop_at_step))
        if args.sample_plan:
            callbacks.append(FixedPlanTelemetryCallback(
                args.sample_plan.resolve(), output_dir / "fixed_plan_step_telemetry.jsonl"
            ))
        trainer = trainer_class(
            model=model, args=train_args, train_dataset=train_set, eval_dataset=eval_set,
            data_collator=AssistantOnlyCollator(tokenizer.pad_token_id),
            processing_class=tokenizer,
            callbacks=callbacks,
        )
        if fixed_indices is not None:
            trainer.fixed_sample_indices = fixed_indices
        result = trainer.train(resume_from_checkpoint=str(resume_checkpoint) if resume_checkpoint else None)
        final_adapter = output_dir / "final-adapter"
        trainer.save_model(str(final_adapter))
        tokenizer.save_pretrained(str(final_adapter))
        state = trainer.state
        session.update({
            "status": "COMPLETED", "ended_at": utc_now(), "duration_seconds": time.perf_counter() - started,
            "global_step": state.global_step, "epoch": state.epoch,
            "train_loss": result.training_loss,
            "log_history": state.log_history,
            "peak_vram_bytes": torch.cuda.max_memory_allocated(),
            "final_adapter": str(final_adapter.relative_to(ROOT)),
            "sampling_policy": sampling_policy,
            "fixed_sample_plan": fixed_plan_metadata,
        })
        manifest.update({
            "status": "COMPLETED", "ended_at": session["ended_at"],
            "global_step": state.global_step, "epoch": state.epoch,
            "train_loss": result.training_loss, "peak_vram_bytes": session["peak_vram_bytes"],
            "hardware": {"gpu": torch.cuda.get_device_name(0),
                         "vram_bytes": torch.cuda.get_device_properties(0).total_memory},
            "checkpoints": [str(path.relative_to(ROOT)) for path in sorted(output_dir.glob("checkpoint-*"))],
            "final_adapter": str(final_adapter.relative_to(ROOT)), "sessions": sessions,
        })
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({key: manifest[key] for key in (
            "status", "global_step", "epoch", "train_loss", "peak_vram_bytes", "final_adapter"
        )}, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        session.update({
            "status": "FAILED", "ended_at": utc_now(), "duration_seconds": time.perf_counter() - started,
            "error_type": type(exc).__name__, "error": str(exc), "traceback": traceback.format_exc(),
        })
        manifest.update({"status": "FAILED", "ended_at": session["ended_at"], "sessions": sessions})
        if torch.cuda.is_available():
            manifest["peak_vram_bytes"] = torch.cuda.max_memory_allocated()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        raise


if __name__ == "__main__":
    raise SystemExit(main())
