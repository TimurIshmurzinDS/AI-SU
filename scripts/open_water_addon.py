"""Strict three-year/AOI contract and audited copy for a data-only addon.

Temporal completeness is not classification accuracy. This module never
promotes COMPUTED_UNVALIDATED products or repairs missing observations.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile

from backend.eo.aoi_registry import load_registry, select_component
from backend.eo.archive_jobs import _encoded, _load
from backend.eo.full_extent import METHOD_VERSION
from scripts.build_private_container_bundle import _copy_verified_open_water_archive, sha256


START, END = "2023-10-21", "2026-10-21"
MONTHS = ([f"2023-{month:02d}" for month in range(10, 13)]
          + [f"{year}-{month:02d}" for year in (2024, 2025) for month in range(1, 13)]
          + [f"2026-{month:02d}" for month in range(1, 11)])
COMPONENTS = {"BALKHASH_LAKE": "balkhash-search-envelope-5km-v1",
              "ILI_KAZAKHSTAN_RIVER": "ili-kazakhstan-search-corridor-1.5km-v1",
              "ILI_DELTA": "ili-delta-ramsar-west-analytical-envelope-v1"}


def archive_contract(source: Path, *, registry: dict | None = None) -> dict:
    source = Path(source)
    if source.is_symlink() or not source.is_dir() or any(p.is_symlink() for p in source.rglob("*")):
        raise ValueError("ADDON_ARCHIVE_DIRECTORY_OR_LINK_INVALID")
    paths = sorted(p for p in source.glob("open-s2-*") if p.is_dir())
    plans = [(path, _load(path / "plan.json")) for path in paths]
    scopes = [plan.get("provenance", {}).get("scope") for _, plan in plans]
    if len(plans) != 3 or set(scopes) != set(COMPONENTS):
        raise ValueError("ADDON_ARCHIVE_THREE_UNIQUE_SCOPES_REQUIRED")
    registry = load_registry() if registry is None else registry
    records = []
    for path, plan in plans:
        if plan.get("start") != START or plan.get("end") != END or plan.get("months") != MONTHS:
            raise ValueError("ADDON_ARCHIVE_THREE_YEAR_PERIOD_REQUIRED")
        grid, provenance = plan["grid"], plan["provenance"]
        if grid.get("method_version") != METHOD_VERSION:
            raise ValueError("ADDON_ARCHIVE_METHOD_MISMATCH")
        if grid.get("crs") != "EPSG:6933" or grid.get("resolution_m") != 30:
            raise ValueError("ADDON_ARCHIVE_GRID_MISMATCH")
        scope = provenance["scope"]
        expected = select_component(registry, component_id=COMPONENTS[scope], object_scope=scope)
        checksum = hashlib.sha256(_encoded(grid["geometry"])).hexdigest()
        if (checksum != expected["geometry_sha256"] or grid.get("geometry_sha256") != checksum
                or provenance.get("geometry_sha256") != checksum
                or provenance.get("component_id") != expected["component_id"]):
            raise ValueError("ADDON_ARCHIVE_AOI_MISMATCH")
        policy = expected.get("analysis_policy") or {"target_association": "ALL_CLASSIFIED_WATER_WITHIN_AOI"}
        if plan.get("target_association") != policy["target_association"]:
            raise ValueError("ADDON_ARCHIVE_ASSOCIATION_MISMATCH")
        if policy["target_association"] == "CONNECTED_TO_REFERENCE_SEED":
            reference = select_component(registry, component_id=policy["reference_component_id"])
            seed = plan.get("reference_seed") or {}
            if (seed.get("component_id") != reference["component_id"]
                    or seed.get("geometry_sha256") != reference["geometry_sha256"]
                    or hashlib.sha256(_encoded(seed.get("geometry"))).hexdigest() != reference["geometry_sha256"]):
                raise ValueError("ADDON_ARCHIVE_ASSOCIATION_REFERENCE_MISMATCH")
        records.append({"job_id": path.name, "scope": scope, "component_id": expected["component_id"],
                        "geometry_sha256": checksum})
    return {"period": {"start": START, "end": END}, "expected_months": 111,
            "method_version": METHOD_VERSION, "scopes": sorted(scopes), "jobs": records}


def prepare_archive(source: Path, target: Path, *, registry: dict | None = None) -> dict:
    source, target = Path(source), Path(target)
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Refusing to overwrite addon target: {target}")
    if source.is_symlink():
        raise ValueError("ADDON_ARCHIVE_DIRECTORY_OR_LINK_INVALID")
    source, target = source.resolve(strict=True), target.resolve()
    if target.is_relative_to(source):
        raise ValueError("ADDON_TARGET_INSIDE_SOURCE")
    contract = archive_contract(source, registry=registry)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Only this newly created, owned staging directory is auto-cleaned.
    # Existing source/target data is never recursively removed.
    with tempfile.TemporaryDirectory(prefix=".owa-", dir=target.parent) as temporary:
        copied = Path(temporary) / "archive"
        verified = _copy_verified_open_water_archive(source, copied)
        audit = json.loads((copied / "numerical-audit.json").read_text(encoding="utf-8"))
        if audit["expected_months"] != 111 or audit["checked_months"] != 111 or audit["temporal_state"] != "COMPLETE":
            raise ValueError("ADDON_ARCHIVE_ALL_111_MONTHS_REQUIRED")
        files = {p.relative_to(copied).as_posix(): {"bytes": p.stat().st_size, "sha256": sha256(p)}
                 for p in sorted(copied.rglob("*")) if p.is_file()}
        manifest = {"schema": "ai-su-open-water-preparation/v1", **contract,
                    "created_at": datetime.now(timezone.utc).isoformat(), "files": files,
                    "numeric_audit": verified["numerical_audit"], "scientific_validation": audit["scientific_validation"],
                    "limitations": audit["limitations"]}
        (copied / "archive-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        copied.replace(target)
    return manifest
