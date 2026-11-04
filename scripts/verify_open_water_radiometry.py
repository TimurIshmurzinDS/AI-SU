"""Explicit resumable original-JP2 checks; never triggered by analysis/chat."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from backend.eo.archive_jobs import _atomic_json, _load, _sha
from backend.eo.source_radiometry import metadata_checksum, validated_offsets, verify_scene


def verify_inventory(inventory: Path, output_root: Path, *, workers=2, offline=False):
    if type(workers) is not int or not 1 <= workers <= 4:
        raise ValueError("RADIOMETRY_WORKER_BUDGET_INVALID")
    supplied = json.loads(Path(inventory).read_text(encoding="utf-8"))
    unique = {}
    for source in supplied["scenes"]:
        raw = source["raw_metadata"]
        unique[metadata_checksum(raw)] = raw
    if not unique:
        raise ValueError("RADIOMETRY_INVENTORY_EMPTY")
    output_root = Path(output_root).resolve()
    output_root.mkdir(parents=True, exist_ok=True)
    snapshot = output_root / "inventory.json"
    inventory_document = {"schema": "earth-search-radiometry-inventory/v1",
                          "scenes": [{"raw_metadata": raw} for _, raw in sorted(unique.items())]}
    if snapshot.exists():
        if _load(snapshot) != inventory_document:
            raise ValueError("RADIOMETRY_EXISTING_INVENTORY_MISMATCH")
    else:
        _atomic_json(snapshot, inventory_document)
    verified, failures = [], []

    def check(checksum, raw):
        record = output_root / "records" / (checksum + ".json")
        try:
            if record.exists():
                evidence = _load(record)
                offsets = validated_offsets(raw, evidence)
                return {"scene_id": raw["id"], "metadata_sha256": checksum,
                        "relative_path": str(record.relative_to(output_root)).replace("\\", "/"),
                        "sha256": _sha(record), "effective_offsets": offsets}, None
            if offline:
                raise ValueError("RADIOMETRY_RECORD_NOT_AVAILABLE_OFFLINE")
            for attempt in range(3):
                try:
                    evidence = verify_scene(raw)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(1)
            offsets = validated_offsets(raw, evidence)
            _atomic_json(record, evidence)
            return {"scene_id": raw["id"], "metadata_sha256": checksum,
                    "relative_path": str(record.relative_to(output_root)).replace("\\", "/"),
                    "sha256": _sha(record), "effective_offsets": offsets}, None
        except Exception as exc:
            return None, {"scene_id": raw["id"], "metadata_sha256": checksum,
                          "error_type": type(exc).__name__, "reason": str(exc)[:500]}

    def report():
        return {"schema": "earth-search-radiometry-registry/v1",
                "generated_at": datetime.now(timezone.utc).isoformat(), "expected_scenes": len(unique),
                "verified_scenes": len(verified), "failed_scenes": len(failures),
                "pending_scenes": len(unique) - len(verified) - len(failures),
                "state": "COMPLETE" if len(verified) == len(unique) else "PARTIAL",
                "inventory_sha256": _sha(snapshot),
                "records": sorted(verified, key=lambda row: row["metadata_sha256"]),
                "failures": sorted(failures, key=lambda row: row["metadata_sha256"]),
                "limitations": ["Original/COG DN translation checks only, not classification accuracy.",
                                "Failed or missing source checks do not authorize guessed calibration."]}

    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="source-radiometry") as pool:
        tasks = [pool.submit(check, checksum, raw) for checksum, raw in sorted(unique.items())]
        for task in as_completed(tasks):
            value, failure = task.result()
            (failures if failure else verified).append(failure or value)
            status = report()
            _atomic_json(output_root / "progress.json", status)
            print(json.dumps({key: status[key] for key in ("verified_scenes", "failed_scenes", "pending_scenes")}), flush=True)
    result = report()
    _atomic_json(output_root / "manifest.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inventory", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--offline", action="store_true", help="Check saved records without any remote reads")
    args = parser.parse_args()
    result = verify_inventory(args.inventory, args.output_root, workers=args.workers, offline=args.offline)
    return 0 if result["state"] == "COMPLETE" else 2


if __name__ == "__main__":
    raise SystemExit(main())
