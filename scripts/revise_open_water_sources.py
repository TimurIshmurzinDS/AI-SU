"""Explicit offline source revision helpers; never mutate existing archive jobs."""
from __future__ import annotations

from calendar import monthrange
from contextlib import ExitStack
from datetime import date, datetime, timezone
import hashlib
from pathlib import Path
import shutil
import tempfile

from shapely.geometry import shape

from backend.eo.archive_jobs import (_encoded, _load, _sha, _atomic_json, _checkpoint,
                                    job_lock, load_month_result, _state)
from backend.eo.full_extent import METHOD_VERSION, summarize_full_extent
from backend.eo.open_archive import normalize_open_scene, scene_footprint
from backend.eo.source_radiometry import load_evidence, metadata_checksum


def numerical_inputs_equal(old: list[dict], new: list[dict]) -> bool:
    """Compare actual reader/compositing inputs, not merely IDs or STAC wrappers.

    Equality does not itself validate calibration: revised_catalogues performs
    strict normalization first. Retaining old objects/order when equal remains
    the caller's responsibility so source-index provenance is not rewritten.
    """
    keys = ("scene_id", "collection", "acquisition_datetime", "geometry", "cloud_cover",
            "bands", "processing_baseline", "radiometry_policy", "radiometry_fingerprint")

    def rank(scene):
        cloud = scene.get("cloud_cover")
        return (float(cloud) if isinstance(cloud, (int, float)) else 101,
                scene["acquisition_datetime"], scene["scene_id"])

    return (len(old) == len(new) and all(
        {key: first.get(key) for key in keys} == {key: second.get(key) for key in keys}
        for first, second in zip(sorted(old, key=rank), sorted(new, key=rank))))


def revised_catalogues(plan: dict, census: dict, registry_root: Path) -> dict[str, dict]:
    """Partition a complete census over the unchanged exact AOI/month windows.

    No discovery/download is implicit here. An in-AOI ambiguous source without
    bound calibration aborts; other genuine rejected sources remain explicit.
    """
    catalogue = census["catalogue"]
    if (catalogue.get("state") != "COMPLETE" or catalogue.get("next_request")
            or catalogue.get("start") != plan["start"] or catalogue.get("end") != plan["end"]
            or catalogue.get("collection") != plan["collection"]
            or census.get("scope") != plan["provenance"]["scope"]
            or census.get("geometry_sha256") != plan["grid"]["geometry_sha256"]):
        raise ValueError("SOURCE_REVISION_COMPLETE_MATCHING_CENSUS_REQUIRED")
    if plan["grid"].get("method_version") != METHOD_VERSION:
        raise ValueError("SOURCE_REVISION_OBSOLETE_METHOD")
    if hashlib.sha256(_encoded(plan["grid"]["geometry"])).hexdigest() != plan["grid"]["geometry_sha256"]:
        raise ValueError("SOURCE_REVISION_AOI_CHECKSUM_MISMATCH")
    aoi = shape(plan["grid"]["geometry"])
    by_id = {}
    raws = []
    for source in catalogue.get("scenes", []):
        if not isinstance(source.get("raw_metadata"), dict):
            raise ValueError("SOURCE_REVISION_RAW_SOURCE_REQUIRED")
        raws.append(source["raw_metadata"])
    raws.extend(census.get("radiometry_candidates", []))
    raws.extend(census.get("other_rejected_snapshots", []))
    for raw in raws:
        identity = raw["id"]
        if identity in by_id and metadata_checksum(by_id[identity]) != metadata_checksum(raw):
            raise ValueError("SOURCE_REVISION_CONFLICTING_RAW_SNAPSHOTS")
        by_id[identity] = raw
    for rejection in catalogue.get("rejected", []):
        if rejection["scene_id"] not in by_id:
            raise ValueError("SOURCE_REVISION_REJECTED_FOOTPRINT_MISSING")
    fingerprint = hashlib.sha256(_encoded(census)).hexdigest()
    result = {}
    for month in plan["months"]:
        year, number = map(int, month.split("-"))
        result[month] = {"provider": "earth_search_open", "collection": plan["collection"],
            "state": "COMPLETE", "start": max(plan["start"], month + "-01"),
            "end": min(plan["end"], f"{month}-{monthrange(year, number)[1]:02d}"),
            "scenes": [], "rejected": [], "excluded_outside_aoi_count": 0,
            "excluded_outside_aoi_scene_ids": [], "requires_credentials": False,
            "source_revision": {"census_fingerprint_sha256": fingerprint}}
    for identity, raw in sorted(by_id.items()):
        try:
            footprint = scene_footprint(raw)
            observed = str(raw["properties"]["datetime"])
            acquired = date.fromisoformat(observed[:10]).isoformat()
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ValueError("SOURCE_REVISION_VALID_FOOTPRINT_AND_DATE_REQUIRED") from None
        if raw.get("collection") != plan["collection"] or not plan["start"] <= acquired <= plan["end"]:
            raise ValueError("SOURCE_REVISION_SOURCE_OUTSIDE_REQUESTED_COLLECTION_OR_PERIOD")
        monthly = result[acquired[:7]]
        if not footprint.intersects(aoi):
            monthly["excluded_outside_aoi_count"] += 1
            monthly["excluded_outside_aoi_scene_ids"].append(identity)
            continue
        try:
            source = normalize_open_scene(raw, radiometry_evidence=load_evidence(registry_root, raw))
        except ValueError as exc:
            if "RADIOMETRY" in str(exc):
                raise
            monthly["rejected"].append({"scene_id": identity, "reason": str(exc),
                "metadata_sha256": metadata_checksum(raw), "raw_metadata": raw})
        else:
            monthly["scenes"].append(source)
    for monthly in result.values():
        monthly["scenes"].sort(key=lambda source: (source["acquisition_datetime"], source["scene_id"]))
    return result


def _closed_registry(root: Path) -> dict:
    """Check closed inventory, bound record bytes and calibration without HTTP."""
    manifest = _load(root / "manifest.json")
    inventory = _load(root / "inventory.json")
    unique = {metadata_checksum(row["raw_metadata"]): row["raw_metadata"] for row in inventory["scenes"]}
    records = manifest.get("records", [])
    if (manifest.get("schema") != "earth-search-radiometry-registry/v1"
            or manifest.get("state") != "COMPLETE" or manifest.get("failed_scenes") != 0
            or manifest.get("pending_scenes") != 0 or manifest.get("failures")
            or manifest.get("expected_scenes") != len(unique)
            or manifest.get("verified_scenes") != len(unique)
            or len(records) != len(unique)
            or {row["metadata_sha256"] for row in records} != set(unique)
            or manifest.get("inventory_sha256") != _sha(root / "inventory.json")):
        raise ValueError("SOURCE_REVISION_CLOSED_REGISTRY_REQUIRED")
    from backend.eo.source_radiometry import validated_offsets
    for row in records:
        checksum = row["metadata_sha256"]
        relative = "records/" + checksum + ".json"
        if (row["relative_path"] != relative or _sha(root / relative) != row["sha256"]
                or row["scene_id"] != unique[checksum]["id"]):
            raise ValueError("SOURCE_REVISION_REGISTRY_RECORD_MISMATCH")
        evidence = load_evidence(root, unique[checksum])
        if evidence is None or validated_offsets(unique[checksum], evidence) != row["effective_offsets"]:
            raise ValueError("SOURCE_REVISION_REGISTRY_EVIDENCE_INVALID")
    return manifest


def _checkpoint_summaries(job: Path, plan: dict, month: str, *, complete: bool) -> dict:
    summaries = {}
    for tile in plan["grid"]["tiles"]:
        stem = job / "months" / month / tile["tile_id"]
        exists = stem.with_suffix(".tif").exists() or stem.with_suffix(".json").exists()
        summary = _checkpoint(job, month, tile)
        if (exists or complete) and summary is None:
            raise ValueError("SOURCE_REVISION_CHECKPOINT_INTEGRITY_FAILED")
        if summary is not None:
            summaries[tile["tile_id"]] = summary
    return summaries


def prepare_revision(source: Path, target: Path, census_root: Path, registry_root: Path,
                     *, registry: dict | None = None) -> dict:
    """Copy stopped jobs into a new audited dataset, never activate it implicitly.

    Existing scientific plans/IDs remain parameter hashes. The separate receipt
    binds this dataset revision to census, registry, old/new catalogue and result
    hashes. TIFFs are byte-copied, never hardlinked into mutable worker output.
    """
    from scripts.open_water_addon import archive_contract
    from scripts.audit_open_water_products import audit_archive

    source, target, census_root, registry_root = map(Path, (source, target, census_root, registry_root))
    if target.exists() or target.is_symlink():
        raise FileExistsError("SOURCE_REVISION_TARGET_EXISTS")
    for path in (source, census_root, registry_root):
        if path.is_symlink() or not path.is_dir() or any(p.is_symlink() for p in path.rglob("*")):
            raise ValueError("SOURCE_REVISION_LINK_OR_DIRECTORY_INVALID")
    source, target = source.resolve(strict=True), target.resolve()
    census_root, registry_root = census_root.resolve(strict=True), registry_root.resolve(strict=True)
    if target.is_relative_to(source):
        raise ValueError("SOURCE_REVISION_TARGET_INSIDE_SOURCE")
    contract = archive_contract(source, registry=registry)
    paths = [source / row["job_id"] for row in contract["jobs"]]
    with ExitStack() as locks:
        for path in paths:
            locks.enter_context(job_lock(path))
            if _load(path / "status.json").get("state") == "RUNNING":
                raise ValueError("SOURCE_REVISION_STOPPED_JOBS_REQUIRED")
        _closed_registry(registry_root)
        census_manifest = _load(census_root / "manifest.json")
        if (census_manifest.get("discovery_state") != "COMPLETE"
                or {row["job_id"] for row in census_manifest.get("scopes", [])} != {p.name for p in paths}
                or any(row.get("state") != "COMPLETE" for row in census_manifest.get("scopes", []))):
            raise ValueError("SOURCE_REVISION_COMPLETE_CENSUS_REQUIRED")
        catalogues, input_hashes = {}, {}
        for path in paths:
            census_path = census_root / (path.name + ".json")
            census = _load(census_path)
            other = census_root / (path.name + ".other-rejected-snapshots.json")
            if other.exists():
                census["other_rejected_snapshots"] = _load(other)["scenes"]
                input_hashes[other.name] = _sha(other)
            input_hashes[census_path.name] = _sha(census_path)
            catalogues[path.name] = revised_catalogues(_load(path / "plan.json"), census, registry_root)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".owr-", dir=target.parent) as temporary:
            copied = Path(temporary) / "archive"
            shutil.copytree(source, copied, ignore=shutil.ignore_patterns(".worker.lock"))
            references = copied / "references"
            references.mkdir(exist_ok=True)
            current = references / "radiometry"
            old_registry_sha = _sha(current / "manifest.json") if (current / "manifest.json").exists() else None
            if current.exists():
                history = references / ("radiometry-history-" + (old_registry_sha or "unsealed"))
                if history.exists():
                    raise ValueError("SOURCE_REVISION_REGISTRY_HISTORY_CONFLICT")
                current.rename(history)
            shutil.copytree(registry_root, current)
            census_copy = references / "source-revision-census"
            if census_copy.exists():
                raise ValueError("SOURCE_REVISION_CENSUS_HISTORY_CONFLICT")
            shutil.copytree(census_root, census_copy)
            _closed_registry(current)
            receipt = {"schema": "open-water-source-revision/v1", **contract,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "source_registry_manifest_sha256": _sha(registry_root / "manifest.json"),
                "previous_registry_manifest_sha256": old_registry_sha,
                "census_manifest_sha256": _sha(census_root / "manifest.json"), "census_files": input_hashes,
                "reused_months": 0, "reset_months": [], "metadata_corrections": [], "months": [],
                "scientific_validation": "COMPUTED_UNVALIDATED",
                "limitations": ["Source calibration and numerical audit are not classification accuracy validation.",
                    "Missing months and real cloud/ice/source limitations remain explicit; not an accepted full archive."]}
            for original in paths:
                job = copied / original.name
                plan = _load(job / "plan.json")
                for month, new in catalogues[job.name].items():
                    folder = job / "months" / month
                    old_path, result_path = folder / "catalogue.json", folder / "result.json"
                    old = _load(old_path) if old_path.exists() else None
                    row = {"job_id": job.name, "month": month,
                        "previous_catalogue_sha256": _sha(old_path) if old else None,
                        "previous_result_sha256": _sha(result_path) if result_path.exists() else None}
                    equivalent = old is not None and numerical_inputs_equal(old["scenes"], new["scenes"])
                    completed = result_path.exists()
                    if not equivalent:
                        # Deletion is confined to this invocation's owned copy.
                        if folder.exists():
                            shutil.rmtree(folder)
                        row["action"] = "RESET_CHANGED_INPUTS" if old else "NEW_CATALOGUE"
                        if old is not None:
                            receipt["reset_months"].append({"job_id": job.name, "month": month})
                    else:
                        summaries = _checkpoint_summaries(job, plan, month, complete=completed)
                        new["scenes"] = old["scenes"]  # Preserve source-index mapping and raw provenance.
                        row["action"] = "REUSE_PUBLISHED" if completed else "REUSE_CHECKPOINTS"
                        if completed:
                            summary = load_month_result(job, month)
                            receipt["reused_months"] += 1
                            corrected = (summary.get("catalogue_state") != new["state"]
                                or summary.get("rejected_scene_count", 0) != len(new["rejected"])
                                or old.get("rejected", []) != new["rejected"])
                            if corrected:
                                base = summarize_full_extent(plan["grid"], summaries, minimum_coverage=plan["minimum_coverage"])
                                state = base["state"]
                                if not new["scenes"]:
                                    state = "UNAVAILABLE"
                                elif (new["state"] != "COMPLETE" or new["rejected"]) and state == "COMPLETE":
                                    state = "PARTIAL_CATALOGUE"
                                summary.update(state=state, catalogue_state=new["state"], rejected_scene_count=len(new["rejected"]))
                                wrapper = _load(result_path)
                                wrapper["summary"] = summary
                                _atomic_json(result_path, wrapper)
                                receipt["metadata_corrections"].append({"job_id": job.name, "month": month})
                    # History is outside the monthly worker directory and immutable by workers.
                    for filename, checksum in (("catalogue.json", row["previous_catalogue_sha256"]),
                                               ("result.json", row["previous_result_sha256"])):
                        if checksum:
                            backup = job / "source-revision-history" / month / filename
                            backup.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copyfile(original / "months" / month / filename, backup)
                            if _sha(backup) != checksum:
                                raise ValueError("SOURCE_REVISION_HISTORY_COPY_FAILED")
                    _atomic_json(folder / "catalogue.json", new)
                    row["catalogue_sha256"] = _sha(folder / "catalogue.json")
                    row["result_sha256"] = _sha(result_path) if result_path.exists() else None
                    receipt["months"].append(row)
                for filename in ("result.json", "publication.json", "cancel.json"):
                    if (job / filename).exists():
                        history = job / "source-revision-history" / filename
                        history.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(job / filename, history)
                        (job / filename).unlink()
                _state(job, "PLANNED", source_revision=True, deferred_months=[])
            audit = audit_archive(copied)
            if audit["verification_state"] != "PASS" or audit["checked_months"] != receipt["reused_months"]:
                raise ValueError("SOURCE_REVISION_COPIED_AUDIT_FAILED")
            _atomic_json(copied / "source-revision-numerical-audit.json", audit)
            receipt["numeric_audit"] = {key: audit[key] for key in ("verification_state", "temporal_state", "checked_months", "expected_months")}
            receipt["numeric_audit"]["sha256"] = _sha(copied / "source-revision-numerical-audit.json")
            receipt["revision_id"] = hashlib.sha256(_encoded(receipt)).hexdigest()
            _atomic_json(copied / "source-revision.json", receipt)
            if target.exists():
                raise FileExistsError("SOURCE_REVISION_TARGET_EXISTS")
            copied.rename(target)
            return receipt
