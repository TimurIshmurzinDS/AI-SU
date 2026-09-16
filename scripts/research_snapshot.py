"""Print a secret-free reproducibility manifest; no DB dumps or network calls."""
from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def git(*args: str) -> str | None:
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def build_snapshot() -> dict:
    source_inventory = ROOT / "AI-For-Energy-parser/storage/orchestration/source_inventory/latest.json"
    ontology = ROOT / "AI-For-Energy-parser/src/graph/ontology_schema.py"
    shapes = ROOT / "backend/analytics/shapes/hydro_core_v1.ttl"
    canonical = ROOT / "AI-For-Energy-parser/storage/canonical/semantic/manifest.json"
    projected = ROOT / "AI-For-Energy-parser/storage/graph/export/manifest.json"
    canonical_data = json.loads(canonical.read_text(encoding="utf-8")) if canonical.is_file() else {}
    graph_data = json.loads(projected.read_text(encoding="utf-8")) if projected.is_file() else {}
    status = git("status", "--porcelain")
    return {
        "snapshot_version": "research-snapshot-v1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": git("rev-parse", "HEAD"),
        "git_dirty": bool(status) if status is not None else None,
        "application_scope": "Ile-Balkhash Basin",
        "dwh_schema_version": None,
        "dwh_schema_caveat": "Not queried or dumped by this manifest generator.",
        "graphdb_repository": "hydro-kg (configured deployment name; live repository state not frozen)",
        "ontology_version": "operational-hydro-ontology-current",
        "ontology_sha256": sha256(ontology),
        "shapes_version": "hydro-core-v1",
        "shapes_sha256": sha256(shapes),
        "source_inventory_sha256": sha256(source_inventory),
        "canonical_manifest_sha256": sha256(canonical),
        "graph_export_manifest_sha256": sha256(projected),
        "canonical_counts": {
            "visible_entities": (canonical_data.get("stats") or {}).get("visible_entities"),
            "relations": canonical_data.get("relations"),
            "assertions": canonical_data.get("assertions"),
        },
        "graph_export_counts": {
            key: graph_data.get(key)
            for key in ("entities", "relations", "assertions", "semantic_triples", "provenance_triples")
        },
        "prompt_version_ids": {
            "decision_planner": "decision_pipeline.py:DecisionPlanner.SYSTEM/current",
            "retrieval_planner": "decision_pipeline.py:RetrievalPlanner.SYSTEM/current",
            "synthesizer": "decision_pipeline.py:DecisionSynthesizer.SYSTEM/current",
        },
        "caveats": [
            "Dirty working tree is not a frozen release.",
            "Local manifests may be older than live DWH/GraphDB contents.",
            "No source files, database dump, credentials or connection strings are embedded.",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(build_snapshot(), ensure_ascii=False, indent=2))
