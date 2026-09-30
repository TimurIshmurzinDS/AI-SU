"""Freeze the v0.2.3 DEV-only checkpoint selection without using FINAL TEST."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "research" / "training" / "v0.2.3" / "model_selection.json"
WEIGHTS = {
    "decision_correct": 0.25,
    "answer_correct": 0.20,
    "provenance_correct": 0.15,
    "store_selection_correct": 0.10,
    "entity_resolution_correct": 0.10,
    "abstention_f1": 0.10,
    "faithful": 0.10,
}
CANDIDATES = {
    "repair-200": {
        "adapter": "research/checkpoints/qwen3-8b-qlora-v0.2.3/repair-200/checkpoint-200",
        "dev": "research/runs/finetuned-dev-v0.2.3/repair-200/summary_dev.json",
        "calibration": "research/runs/calibration-v0.2.3/repair-200/summary_internal_calibration.json",
    },
    "full-282": {
        "adapter": "research/checkpoints/qwen3-8b-qlora-v0.2.3/full-282/final-adapter",
        "dev": "research/runs/finetuned-dev-v0.2.3/full-282/summary_dev.json",
        "calibration": "research/runs/calibration-v0.2.3/full-282/summary_internal_calibration.json",
    },
}


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    rows = []
    for name, spec in CANDIDATES.items():
        dev_path = ROOT / spec["dev"]
        calibration_path = ROOT / spec["calibration"]
        dev = json.loads(dev_path.read_text(encoding="utf-8"))
        calibration = json.loads(calibration_path.read_text(encoding="utf-8"))
        metrics = dev["metrics"]["E_QLORA_EVIDENCE_PIPELINE"]
        composite = sum(WEIGHTS[key] * metrics[key] for key in WEIGHTS)
        adapter_weights = ROOT / spec["adapter"] / "adapter_model.safetensors"
        rows.append({
            "candidate": name,
            **spec,
            "dev_composite": composite,
            "dev_metrics": {key: metrics[key] for key in WEIGHTS},
            "format_diagnostics": dev["format_diagnostics"],
            "calibration_hard_gate_pass": calibration["hard_gate_pass"],
            "adapter_sha256": sha(adapter_weights),
            "dev_summary_sha256": sha(dev_path),
            "calibration_summary_sha256": sha(calibration_path),
        })
    rows.sort(key=lambda item: item["dev_composite"], reverse=True)
    selected = rows[0]
    payload = {
        "schema": "ai-energy-v023-model-selection/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "selection_split": "frozen DEV",
        "final_test_used_for_selection": False,
        "evaluation_contract_commit": "e832848f6352935fd8d9dea5ba2184c5acfe443d",
        "response_contract_sha256": "4e06acae0fdf2ab0b586c4b8f23995ccc043abc4a6c934cffc6ca45b307b6aa7",
        "formula": " + ".join(f"{weight:.2f}*{metric}" for metric, weight in WEIGHTS.items()),
        "weights": WEIGHTS,
        "candidates": rows,
        "selected_candidate": selected["candidate"],
        "selected_adapter": selected["adapter"],
        "selected_adapter_sha256": selected["adapter_sha256"],
        "selection_margin": selected["dev_composite"] - rows[1]["dev_composite"],
        "selection_reason": "Highest pre-specified frozen DEV composite; FINAL TEST was not used for selection.",
        "post_selection_tuning_allowed": False,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("selected_candidate", "selected_adapter", "selected_adapter_sha256", "selection_margin")}, indent=2))


if __name__ == "__main__":
    main()
