"""Create and verify a secret-free Research Data Snapshot manifest.

The snapshot does not duplicate production databases.  It freezes their
measured state together with checksums of immutable Raw/Bronze manifests and
the available canonical, KG, spatial and EO artifacts.  Database exports can
be added as files under ``research/exports/<version>`` and are then included
automatically.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str | None:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )
    return result.stdout.strip() if result.returncode == 0 else None


def _files(patterns: Iterable[str]) -> list[dict[str, Any]]:
    found: dict[str, Path] = {}
    for pattern in patterns:
        for path in ROOT.glob(pattern):
            if path.is_file():
                found[path.relative_to(ROOT).as_posix()] = path
    return [
        {"path": name, "bytes": path.stat().st_size, "sha256": _sha256(path)}
        for name, path in sorted(found.items())
    ]


def _live_counts() -> dict[str, Any]:
    try:
        from backend.data_snapshot import collect_counts

        return collect_counts()
    except Exception as exc:  # snapshot creation remains usable offline
        return {"status": "unavailable", "reason": type(exc).__name__}


def _source_registry() -> list[dict[str, Any]]:
    from backend.source_inventory import source_inventory

    try:
        return source_inventory()
    except Exception:
        path = ROOT / "AI-For-Energy-parser/src/sources/registry.json"
        return json.loads(path.read_text(encoding="utf-8"))


def build_manifest(version: str = "v0.1") -> dict[str, Any]:
    groups = {
        "raw_bronze_manifests": _files(
            ["AI-For-Energy-parser/storage/bronze/manifests/**/*.json"]
        ),
        "canonical": _files(
            [
                "AI-For-Energy-parser/storage/canonical/**/*.json",
                "AI-For-Energy-parser/storage/canonical/**/*.jsonl",
                "AI-For-Energy-parser/storage/entities/**/*.json",
            ]
        ),
        "knowledge_graph": _files(
            [
                "AI-For-Energy-parser/storage/graph/export/**/*",
                "AI-For-Energy-parser/storage/graph/**/*.nt",
            ]
        ),
        "spatial_registry": _files(
            [
                "AI-For-Energy-parser/storage/bronze/spatial_representations/*.json",
                "data/derived_gis/**/*.json", "data/derived_gis/**/*.geojson",
                "qgis/data/generated/*.geojson",
            ]
        ),
        "earth_observation": _files(
            [
                "AI-For-Energy-parser/storage/bronze/eo_scenes/**/*.json",
                "data/derived_gis/**/*.tif",
            ]
        ),
        "acceptance_evidence": _files(
            [
                "AI-For-Energy-parser/storage/orchestration/basin_coverage/latest.json",
                "AI-For-Energy-parser/storage/orchestration/source_closure/source_matrix.json",
                "AI-For-Energy-parser/storage/orchestration/runs/full_*.json",
                "AI-For-Energy-parser/storage/orchestration/audit/*.json",
            ]
        ),
        "database_exports": _files([f"research/exports/{version}/**/*"]),
    }
    content_basis = json.dumps(groups, sort_keys=True, separators=(",", ":"))
    closure_path = ROOT / "AI-For-Energy-parser/storage/orchestration/source_closure/source_matrix.json"
    closure = json.loads(closure_path.read_text(encoding="utf-8")) if closure_path.is_file() else {}
    if not closure.get("final_snapshot_allowed"):
        raise RuntimeError("FINAL_SNAPSHOT_BLOCKED_BY_EVIDENCE_CLOSURE_GATE")
    return {
        "schema": "ai-energy-research-snapshot/v1",
        "version": version,
        "snapshot_id": f"research-{version}-{hashlib.sha256(content_basis.encode()).hexdigest()[:16]}",
        "release_status": "FINAL",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "Ile-Balkhash Basin",
        "code": {
            "commit": _git("rev-parse", "HEAD"),
            "dirty": bool(_git("status", "--porcelain")),
        },
        "source_registry": _source_registry(),
        "evidence_closure": {
            "evidence_layer_closed": closure.get("evidence_layer_closed"),
            "final_snapshot_allowed": closure.get("final_snapshot_allowed"),
            "closure_checks": closure.get("closure_checks"),
            "terminal_blockers": closure.get("terminal_blockers"),
            "source_matrix_sha256": _sha256(closure_path),
        },
        "stores": _live_counts(),
        "artifacts": groups,
        "temporal_semantics": {
            "historical_dwh": "preserved full available range",
            "application_window": "2024-01-01 through latest available date at snapshot creation",
        },
        "limitations": [
            "A manifest is not a database dump; database_exports records any operator-provided read-only exports.",
            "EO catalog may be empty even when derived local validation artifacts exist.",
            "Credentials and connection strings are never included.",
        ],
    }


def write_manifest(path: Path, *, version: str = "v0.1") -> dict[str, Any]:
    payload = build_manifest(version)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    os.replace(temporary, path)
    return payload


def verify_manifest(payload: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    for group, records in (payload.get("artifacts") or {}).items():
        for record in records:
            path = ROOT / str(record.get("path") or "")
            if not path.is_file():
                errors.append(f"{group}: missing {record.get('path')}")
            elif _sha256(path) != record.get("sha256"):
                errors.append(f"{group}: checksum mismatch {record.get('path')}")
    return errors
