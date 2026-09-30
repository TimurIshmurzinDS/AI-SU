"""Finalize checksums and hand-off instructions after snapshot verification."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "release" / "staging" / "hf-dataset"
SNAPSHOT = OUT / "deployment_snapshot"
SNAPSHOT_MANIFEST = SNAPSHOT / "ai-energy-deployment-snapshot.json"
MANIFEST = OUT / "manifest.json"


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    snapshot = json.loads(SNAPSHOT_MANIFEST.read_text(encoding="utf-8"))
    if snapshot.get("restore_verification") != "VERIFIED":
        raise SystemExit("Deployment snapshot restore is not VERIFIED.")

    restore_target = SNAPSHOT / "restore_deployment_snapshot.ps1"
    shutil.copy2(ROOT / "scripts" / "restore_deployment_snapshot.ps1", restore_target)
    snapshot["files"][restore_target.name] = {
        "sha256": sha(restore_target), "bytes": restore_target.stat().st_size
    }
    SNAPSHOT_MANIFEST.write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    card_path = OUT / "README.md"
    card = card_path.read_text(encoding="utf-8")
    deployment = """

## Deployment snapshot

`deployment_snapshot/` is a private, restore-verified hand-off of the current application data layer. Its immutable manifest records 404,501 rows across 24 physical DWH tables (plus 25 views) and 22,767 GraphDB triples across four named graphs. It excludes the application user/authentication database.

Place the extracted dataset directory beside the AI-For-Energy source/image bundles. The Windows one-command installer discovers `ai-energy-deployment-snapshot.json`, checks SHA-256 hashes, creates the GraphDB repository when needed, restores both stores and verifies counts before starting the application.
"""
    if "## Deployment snapshot" not in card:
        card_path.write_text(card.rstrip() + deployment + "\n", encoding="utf-8")

    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    manifest["deployment_snapshot"] = {
        "path": "deployment_snapshot/ai-energy-deployment-snapshot.json",
        "restore_verification": "VERIFIED",
        "dwh_table_rows_sum": snapshot["dwh"]["table_rows_sum"],
        "dwh_tables": snapshot["dwh"]["tables"],
        "dwh_views": snapshot["dwh"]["views"],
        "graphdb_total_triples": snapshot["graphdb"]["total_triples"],
        "graphdb_named_graphs": len(snapshot["graphdb"]["named_graph_counts"]),
    }
    manifest["files"] = {}
    for path in sorted(OUT.rglob("*")):
        if path.is_file() and path != MANIFEST:
            relative = path.relative_to(OUT).as_posix()
            manifest["files"][relative] = {
                "sha256": sha(path), "bytes": path.stat().st_size
            }
    MANIFEST.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["deployment_snapshot"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
