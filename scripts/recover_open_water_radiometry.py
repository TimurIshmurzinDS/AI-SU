"""Explicit future-catalogue recovery after source verification; dry-run default.

Apply requires exclusive locks on all jobs. Already-computed affected months
require a new job revision; this command never silently revises their pixels.
"""
from __future__ import annotations

import argparse
from calendar import monthrange
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil

from shapely.geometry import shape

from backend.eo.archive_jobs import METHOD_VERSION, _atomic_json, _load, _sha, job_lock
from backend.eo.open_archive import normalize_open_scene
from backend.eo.source_radiometry import load_evidence, metadata_checksum


def recover_archive(root: Path, registry: Path, *, apply=False, job_ids=None):
    root, registry = Path(root).resolve(strict=True), Path(registry).resolve(strict=True)
    manifest = _load(registry / "manifest.json")
    if manifest.get("pending_scenes") != 0:
        raise ValueError("RADIOMETRY_RECOVERY_REGISTRY_STILL_RUNNING")
    if manifest["inventory_sha256"] != _sha(registry / "inventory.json"):
        raise ValueError("RADIOMETRY_RECOVERY_INVENTORY_CHECKSUM_MISMATCH")
    inventory = _load(registry / "inventory.json")
    by_id = {}
    for row in inventory["scenes"]:
        raw = row["raw_metadata"]
        by_id.setdefault(raw["id"], {})[metadata_checksum(raw)] = raw
    verified = {row["metadata_sha256"]: row for row in manifest["records"]}
    paths = sorted(path for path in root.glob("open-s2-*") if path.is_dir())
    if job_ids is not None:
        known = {path.name: path for path in paths}
        if (not isinstance(job_ids, (list, tuple)) or not job_ids
                or any(not isinstance(job_id, str) or job_id not in known for job_id in job_ids)):
            raise ValueError("RADIOMETRY_RECOVERY_JOB_SELECTION_INVALID")
        paths = sorted({known[job_id] for job_id in job_ids})
    changes, unique = [], set()
    with ExitStack() as locks:
        if apply:
            for path in paths:
                locks.enter_context(job_lock(path))
        for path in paths:
            plan = _load(path / "plan.json")
            if plan["grid"].get("method_version") != METHOD_VERSION:
                raise ValueError("RADIOMETRY_RECOVERY_OBSOLETE_JOB")
            aoi = shape(plan["grid"]["geometry"])
            for catalogue_path in sorted((path / "months").glob("*/catalogue.json")):
                catalogue = _load(catalogue_path)
                month = catalogue_path.parent.name
                year, number = map(int, month.split("-"))
                first = max(plan["start"], month + "-01")
                last = min(plan["end"], f"{month}-{monthrange(year, number)[1]:02d}")
                accepted = {source["scene_id"]: source for source in catalogue["scenes"]}
                remaining, restored = [], []
                for rejection in catalogue.get("rejected", []):
                    candidates = by_id.get(rejection.get("scene_id"), {})
                    if rejection.get("reason") != "OPEN_RADIOMETRY_VERIFICATION_REQUIRED" or len(candidates) != 1:
                        remaining.append(rejection)
                        continue
                    checksum, raw = next(iter(candidates.items()))
                    if checksum not in verified:
                        remaining.append(rejection)
                        continue
                    reference = verified[checksum]
                    relative = "records/" + checksum + ".json"
                    if (reference["relative_path"] != relative
                            or _sha(registry / relative) != reference["sha256"]):
                        raise ValueError("RADIOMETRY_RECOVERY_RECORD_CHECKSUM_MISMATCH")
                    evidence = load_evidence(registry, raw)
                    if evidence is None:
                        raise ValueError("RADIOMETRY_RECOVERY_RECORD_MISSING")
                    normalized = normalize_open_scene(raw, radiometry_evidence=evidence)
                    if (normalized["collection"] != plan["collection"]
                            or not first <= normalized["acquisition_datetime"][:10] <= last
                            or not shape(normalized["geometry"]).intersects(aoi)):
                        raise ValueError("RADIOMETRY_RECOVERY_SOURCE_OUTSIDE_REQUEST")
                    existing = accepted.get(normalized["scene_id"])
                    if existing is not None and existing["metadata_sha256"] != normalized["metadata_sha256"]:
                        raise ValueError("RADIOMETRY_RECOVERY_EXISTING_SOURCE_CONFLICT")
                    accepted[normalized["scene_id"]] = normalized
                    restored.append(checksum)
                if not restored:
                    continue
                # Any computed pixels bind a different ordered source set.
                if (catalogue_path.parent / "result.json").exists() or any(catalogue_path.parent.glob("*.tif")):
                    raise ValueError(f"RADIOMETRY_RECOVERY_REQUIRES_NEW_JOB_REVISION:{path.name}:{month}")
                previous_sha = _sha(catalogue_path)
                replacement = {**catalogue,
                               "scenes": sorted(accepted.values(), key=lambda source: (source["acquisition_datetime"], source["scene_id"])),
                               "rejected": remaining,
                               "radiometry_recovery": {"registry_manifest_sha256": _sha(registry / "manifest.json"),
                                                       "previous_catalogue_sha256": previous_sha,
                                                       "restored_metadata_sha256": sorted(restored)}}
                changes.append((path, catalogue_path, previous_sha, replacement, len(restored)))
                unique.update(restored)
        # All input/schema/pixel-dependency checks precede any mutation.
        if apply:
            for path, catalogue_path, previous_sha, replacement, _ in changes:
                history = path / "radiometry-recovery-history" / (previous_sha + ".json")
                if history.exists() and _sha(history) != previous_sha:
                    raise ValueError("RADIOMETRY_RECOVERY_HISTORY_CONFLICT")
            for path, catalogue_path, previous_sha, replacement, _ in changes:
                history = path / "radiometry-recovery-history" / (previous_sha + ".json")
                history.parent.mkdir(parents=True, exist_ok=True)
                if not history.exists():
                    shutil.copyfile(catalogue_path, history)
                if _sha(history) != previous_sha:
                    raise ValueError("RADIOMETRY_RECOVERY_HISTORY_COPY_FAILED")
                _atomic_json(catalogue_path, replacement)
        report = {"generated_at": datetime.now(timezone.utc).isoformat(), "applied": bool(apply),
                  "selected_jobs": [path.name for path in paths],
                  "restored_scenes": sum(change[4] for change in changes),
                  "unique_restored_scenes": len(unique),
                  "changed_catalogues": [{"job_id": path.name, "month": catalogue_path.parent.name,
                                           "previous_sha256": previous_sha, "restored_occurrences": count,
                                           "remaining_rejected": len(replacement["rejected"])}
                                          for path, catalogue_path, previous_sha, replacement, count in changes],
                  "limitations": ["Previously computed affected months require an explicit new job revision.",
                                  "Unverified rejected scenes are not restored or guessed."]}
        if apply:
            _atomic_json(registry / "last-recovery.json", report)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", type=Path, required=True)
    parser.add_argument("--registry-root", type=Path, required=True)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--job-id", action="append", help="recover only this existing job; repeatable")
    args = parser.parse_args()
    try:
        report = recover_archive(args.archive_root, args.registry_root, apply=args.apply, job_ids=args.job_id)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"status": "REJECTED", "reason": str(exc)}))
        return 2
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
