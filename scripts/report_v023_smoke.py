"""Aggregate chunked v0.2.3 smoke telemetry without misreporting resume-local loss."""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "research/checkpoints/qwen3-8b-qlora-v0.2.3/smoke-100"
OUTPUT = ROOT / "research/training/v0.2.3/smoke_100_result.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_sha(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(bytes.fromhex(sha(path)))
    return digest.hexdigest()


def avg(values: list[float]) -> float:
    return sum(values) / len(values)


def main() -> int:
    manifest = json.loads((RUN / "run_manifest.json").read_text(encoding="utf-8"))
    rows = [
        json.loads(line)
        for line in (RUN / "fixed_plan_step_telemetry.jsonl").read_text(encoding="utf-8").splitlines()
        if line
    ]
    rows.sort(key=lambda item: item["optimizer_step"])
    if [row["optimizer_step"] for row in rows] != list(range(1, 101)):
        raise RuntimeError("INCOMPLETE_OR_DUPLICATE_STEP_TELEMETRY")
    losses = [float(row["loss"]) for row in rows]
    grads = [float(row["grad_norm"]) for row in rows]
    log_history = [entry for session in manifest["sessions"] for entry in session.get("log_history") or []]
    eval_loss = next(
        (float(entry["eval_loss"]) for entry in reversed(log_history) if "eval_loss" in entry),
        None,
    )
    adapter = RUN / "final-adapter/adapter_model.safetensors"
    checkpoint = RUN / "checkpoint-100"
    report = {
        "schema": "ai-energy-qlora-v023-smoke-result/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "status": "TRAINING_COMPLETE_CALIBRATION_PENDING",
        "optimizer_steps": len(rows),
        "unique_planned_micro_samples": len({
            index for row in rows for index in row["sample_plan"]["dataset_indices"]
        }),
        "sample_plan_sha256": manifest["fixed_sample_plan"]["sha256"],
        "loss": {
            "cumulative_mean": avg(losses),
            "first10": avg(losses[:10]),
            "last25": avg(losses[-25:]),
            "last10": avg(losses[-10:]),
            "sft_validation": eval_loss,
            "note": "Computed from 100 unique per-step telemetry rows across all resume sessions.",
        },
        "grad_norm": {"min": min(grads), "max": max(grads)},
        "nan_inf_count": sum(
            not math.isfinite(value) for value in [*losses, *grads]
        ),
        "peak_vram_bytes": max(int(session.get("peak_vram_bytes") or 0) for session in manifest["sessions"]),
        "runtime_seconds": sum(float(session.get("duration_seconds") or 0) for session in manifest["sessions"]),
        "resume_sessions": len(manifest["sessions"]),
        "adapter_sha256": sha(adapter),
        "checkpoint_tree_sha256": tree_sha(checkpoint),
        "run_manifest": RUN.relative_to(ROOT).as_posix() + "/run_manifest.json",
    }
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
