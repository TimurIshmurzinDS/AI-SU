from __future__ import annotations

import argparse
import json
from pathlib import Path

from .dataset_builder import build_examples, validate_examples
from .reasoning_eval import build_cases
from .snapshot import verify_manifest, write_manifest
from .sft_dataset import build_sft_dataset, validate_sft_dataset
from .system_bench import build_tasks, write_jsonl


def main() -> int:
    parser = argparse.ArgumentParser(description="Snapshot-bound AI-For-Energy research builder")
    parser.add_argument("--version", default="v0.1")
    parser.add_argument("--output", type=Path, default=Path("research/snapshots/v0.1"))
    args = parser.parse_args()

    manifest_path = args.output / "manifest.json"
    snapshot = write_manifest(manifest_path, version=args.version)
    problems = verify_manifest(snapshot)
    if problems:
        raise SystemExit("Snapshot verification failed: " + "; ".join(problems))

    tasks = build_tasks(snapshot)
    write_jsonl(args.output / "system_bench.jsonl", tasks)
    write_jsonl(
        args.output / "system_bench_dev.jsonl",
        [task for task in tasks if task["evaluation_split"] == "dev"],
    )
    write_jsonl(
        args.output / "system_bench_test.jsonl",
        [task for task in tasks if task["evaluation_split"] == "test"],
    )
    cases = build_cases(tasks)
    (args.output / "reasoning_eval.json").write_text(
        json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    examples = build_examples(tasks)
    errors = validate_examples(examples)
    if errors:
        raise SystemExit("Dataset validation failed: " + "; ".join(errors))
    (args.output / "dataset.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in examples),
        encoding="utf-8",
    )
    sft = build_sft_dataset(
        args.output / "sft", snapshot_id=snapshot["snapshot_id"],
        version=args.version,
        artifact_metadata={
            "created_at": snapshot["created_at"],
            "git_commit": snapshot["code"]["commit"],
            "source_matrix_sha256": snapshot["evidence_closure"]["source_matrix_sha256"],
        },
    )
    sft_errors = validate_sft_dataset(sft)
    if sft_errors:
        raise SystemExit("SFT dataset validation failed: " + "; ".join(sft_errors[:20]))
    snapshot["training_dataset"] = {
        "schema": sft["schema"],
        "manifest": str(args.output / "sft" / "manifest.json"),
        "examples": sft["examples"],
        "temporal_window": sft["temporal_window"],
        "files": sft["files"],
        "synthetic_facts": sft["synthetic_facts"],
        "hidden_reasoning": sft["hidden_reasoning"],
    }
    manifest_path.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps({
        "snapshot_id": snapshot["snapshot_id"], "manifest": str(manifest_path),
        "system_bench_tasks": len(tasks), "reasoning_eval_cases": len(cases),
        "dataset_examples": len(examples),
        "sft_examples": sft["examples"],
        "sft_splits": {key: value["examples"] for key, value in sft["files"].items()},
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
