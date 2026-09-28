"""Validate that QLoRA smoke and resume produced complete finite state."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_CHECKPOINT_FILES = {
    "adapter_config.json", "adapter_model.safetensors", "optimizer.pt",
    "scheduler.pt", "rng_state.pth", "trainer_state.json", "training_args.bin",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--run-dir", type=Path,
        default=ROOT / "research/checkpoints/qwen3-8b-qlora-v0.2.1-smoke",
    )
    parser.add_argument(
        "--output", type=Path,
        default=ROOT / "research/experiments/v0.2.1/training_smoke.json",
    )
    args = parser.parse_args()
    manifest_path = args.run_dir / "run_manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    sessions = manifest.get("sessions") or []
    first = sessions[0] if sessions else {}
    resumed = sessions[1] if len(sessions) > 1 else {}
    checkpoint = args.run_dir / "checkpoint-10"
    present = {path.name for path in checkpoint.glob("*") if path.is_file()}
    missing = sorted(REQUIRED_CHECKPOINT_FILES - present)
    numeric_logs = [
        value for row in first.get("log_history") or []
        for key in ("loss", "grad_norm", "eval_loss")
        if (value := row.get(key)) is not None
    ]
    finite = bool(numeric_logs) and all(math.isfinite(float(value)) for value in numeric_logs)
    resume_passed = (
        first.get("status") == "COMPLETED"
        and first.get("global_step") == 10
        and resumed.get("status") == "COMPLETED"
        and resumed.get("global_step") == 12
        and str(resumed.get("resume_checkpoint") or "").endswith("checkpoint-10")
    )
    payload = {
        "schema": "ai-energy-qlora-smoke-audit/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "passed": finite and not missing and resume_passed,
        "run_manifest_sha256": sha(manifest_path),
        "initial_steps": first.get("global_step"),
        "resumed_steps": resumed.get("global_step"),
        "finite_loss_gradient_eval": finite,
        "initial_train_loss": first.get("train_loss"),
        "eval_losses": [row["eval_loss"] for row in first.get("log_history") or [] if "eval_loss" in row],
        "initial_peak_vram_bytes": first.get("peak_vram_bytes"),
        "resume_peak_vram_bytes": resumed.get("peak_vram_bytes"),
        "checkpoint": checkpoint.relative_to(ROOT).as_posix(),
        "checkpoint_missing_files": missing,
        "checkpoint_files": {
            path.name: {"bytes": path.stat().st_size, "sha256": sha(path)}
            for path in sorted(checkpoint.glob("*")) if path.is_file()
        },
        "resume": {
            "passed": resume_passed,
            "restored_from_step": 10,
            "continued_to_step": resumed.get("global_step"),
            "optimizer_present": (checkpoint / "optimizer.pt").is_file(),
            "scheduler_present": (checkpoint / "scheduler.pt").is_file(),
            "rng_state_present": (checkpoint / "rng_state.pth").is_file(),
            "lora_weights_present": (checkpoint / "adapter_model.safetensors").is_file(),
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
