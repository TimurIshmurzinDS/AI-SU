"""Freeze benchmark v0.2.1 with HPP-system holdout before fine-tuning.

The v0.2 benchmark remains immutable.  v0.2.1 removes the Ili HPP system from
evaluation so it can supply cross-domain training examples without splitting
one HPP/river/station evidence chain across training and evaluation.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research/snapshots/v0.2/system_bench.jsonl"
CLOSURE = ROOT / "AI-For-Energy-parser/storage/orchestration/audit/hpp_hydrology_closure_matrix.json"
OUTPUT = ROOT / "research/benchmarks/v0.2.1"
TRAIN_HPP_NAMES = {
    "Kapshagay hydroelectric plant",
    "Kerbulak hydroelectric plant",
    # Preserve the only source-backed conflict example and one rare partial-
    # evidence example in training without leaking either HPP into DEV/TEST.
    "Верхне-Басканская ГЭС",
    "ГЭС при ТОО «Конаев и компания» [строка реестра 134]",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n"
                            for row in rows), encoding="utf-8")


def main() -> int:
    closure = json.loads(CLOSURE.read_text(encoding="utf-8"))
    records = [row for row in closure["records"] if row["hpp_name"] in TRAIN_HPP_NAMES]
    if {row["hpp_name"] for row in records} != TRAIN_HPP_NAMES:
        raise ValueError("TRAINING_HPP_SYSTEM_NOT_FOUND")
    train_entities = set()
    for row in records:
        train_entities.add(str(row["hpp_entity_id"]))
        train_entities.update(str(item["entity_id"]) for item in row.get("river_relations") or [])
        train_entities.update(str(item["entity_id"]) for item in row.get("reservoir_relations") or [])
        train_entities.update(str(item["station_entity_id"]) for item in row.get("relevant_stations") or [])
    source_rows = [json.loads(line) for line in SOURCE.read_text(encoding="utf-8").splitlines() if line]

    def uses_training_system(task: dict) -> bool:
        group = task.get("group") or {}
        expected = task.get("expected") or {}
        referenced = {str(group.get("facility") or ""), str(group.get("station") or "")}
        for key in ("river_entity_ids", "reservoir_entity_ids", "station_entity_ids"):
            referenced.update(str(value) for value in expected.get(key) or [])
        referenced.discard("")
        return bool(referenced & train_entities)

    rows = [row for row in source_rows if not uses_training_system(row)]
    if not rows or not any((row.get("group") or {}).get("task_family") == "hpp_hydrology_closure"
                           for row in rows):
        raise ValueError("HPP_HYDROLOGY_HOLDOUT_EMPTY")
    dev = [row for row in rows if row.get("evaluation_split") == "dev"]
    test = [row for row in rows if row.get("evaluation_split") == "test"]
    OUTPUT.mkdir(parents=True, exist_ok=True)
    paths = {"all": OUTPUT / "system_bench.jsonl", "dev": OUTPUT / "system_bench_dev.jsonl",
             "test": OUTPUT / "system_bench_test.jsonl"}
    write_jsonl(paths["all"], rows)
    write_jsonl(paths["dev"], dev)
    write_jsonl(paths["test"], test)
    manifest = {
        "schema": "ai-energy-system-benchmark/v1", "version": "v0.2.1",
        "snapshot_id": "research-v0.2-9a38b76d8f5d0228",
        "reason_for_revision": (
            "Pre-training leakage audit found v0.2 evaluates every HPP; v0.2.1 reserves the "
            "Ili HPP/river/station connected component for training and keeps all other systems held out."
        ),
        "parent_benchmark": SOURCE.relative_to(ROOT).as_posix(),
        "parent_sha256": sha(SOURCE), "frozen_before_training": True,
        "training_only_entity_ids": sorted(train_entities),
        "removed_task_ids": sorted({row["task_id"] for row in source_rows} - {row["task_id"] for row in rows}),
        "files": {key: {"path": path.relative_to(ROOT).as_posix(), "sha256": sha(path),
                        "tasks": len(dev if key == "dev" else test if key == "test" else rows)}
                  for key, path in paths.items()},
        "final_test_task_ids": [row["task_id"] for row in test],
        "dev_task_ids": [row["task_id"] for row in dev],
        "selection_contract": "DEV only; TEST exactly once for the selected checkpoint",
    }
    manifest_path = OUTPUT / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"manifest": manifest_path.as_posix(), "sha256": sha(manifest_path),
                      "tasks": len(rows), "dev": len(dev), "test": len(test),
                      "removed": len(source_rows) - len(rows),
                      "training_entities": len(train_entities)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
