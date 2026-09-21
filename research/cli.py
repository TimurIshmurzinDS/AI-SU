from __future__ import annotations

import argparse
import json
from pathlib import Path

from .dataset_builder import build_examples, validate_examples
from .reasoning_eval import build_cases
from .snapshot import verify_manifest, write_manifest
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
    print(json.dumps({
        "snapshot_id": snapshot["snapshot_id"], "manifest": str(manifest_path),
        "system_bench_tasks": len(tasks), "reasoning_eval_cases": len(cases),
        "dataset_examples": len(examples),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

