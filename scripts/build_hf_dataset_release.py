"""Build the private, training-ready Hugging Face dataset hand-off."""

from __future__ import annotations

import collections
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "research" / "datasets" / "sft-v0.2.3"
OUT = ROOT / "release" / "staging" / "hf-dataset"
CONTRACT = ROOT / "research" / "training" / "v0.2.3" / "response_contract.json"
AUDIT = ROOT / "research" / "training" / "v0.2.3" / "dataset_audit.json"
MACHINE_ID = re.compile(r"\b(?:ent|ev|asset)_[0-9a-f]{16,}\b", re.I)
PRIVATE_PATH = re.compile(r"(?i)[A-Z]:[/\\]Users[/\\]")
TOKEN = re.compile(r"(?i)(?:ghp_|github_pat_|hf_[A-Za-z0-9]{12,}|sk-ant-)")


def sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clean(row: dict[str, Any]) -> dict[str, Any]:
    lineage = row.get("lineage") or {}
    return {
        "example_id": row["example_id"],
        "domain": row["domain"],
        "task_family": row["task_family"],
        "behavior_class": row["behavior_class"],
        "phrasing_origin": row.get("phrasing_origin"),
        "generation_rule": row.get("generation_rule"),
        "messages": row["messages"],
        "response": row["response"],
        "lineage": {
            "snapshot_id": lineage.get("snapshot_id"),
            "source_registry_entries": lineage.get("source_registry_entries") or [],
            "lineage_mode": lineage.get("lineage_mode"),
        },
    }


def write_split(name: str) -> tuple[int, dict[str, int], dict[str, int]]:
    source = SOURCE / f"{name}.jsonl"
    target = OUT / "data" / f"{name}.jsonl"
    sources: collections.Counter[str] = collections.Counter()
    decisions: collections.Counter[str] = collections.Counter()
    count = 0
    with source.open(encoding="utf-8") as incoming, target.open("w", encoding="utf-8") as outgoing:
        for raw in incoming:
            if not raw.strip():
                continue
            row = clean(json.loads(raw))
            serialized = json.dumps(row, ensure_ascii=False, separators=(",", ":"))
            if MACHINE_ID.search(serialized) or PRIVATE_PATH.search(serialized) or TOKEN.search(serialized):
                raise RuntimeError(f"release safety validation failed in {name} row {count + 1}")
            outgoing.write(serialized + "\n")
            count += 1
            sources.update(map(str, row["lineage"]["source_registry_entries"]))
            decisions[str(row["response"]["decision"])] += 1
    return count, dict(sorted(sources.items())), dict(sorted(decisions.items()))


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "data").mkdir(parents=True)
    splits = {}
    total_sources: collections.Counter[str] = collections.Counter()
    for name in ("train", "validation"):
        count, sources, decisions = write_split(name)
        total_sources.update(sources)
        path = OUT / "data" / f"{name}.jsonl"
        splits[name] = {
            "examples": count,
            "sha256": sha(path),
            "bytes": path.stat().st_size,
            "source_registry_entries": sources,
            "decisions": decisions,
        }

    shutil.copy2(CONTRACT, OUT / "response_contract.json")
    shutil.copy2(AUDIT, OUT / "dataset_audit.json")
    licensing = {
        "schema": "ai-energy-source-redistribution-review/v1",
        "publication_mode": "PRIVATE_COLLABORATOR_HANDOFF",
        "public_release_allowed": False,
        "sources": [
            {
                "source_registry_id": source,
                "derived_examples": count,
                "raw_assets_included": False,
                "redistribution_status": "UNKNOWN_REVIEW",
                "required_action": "Verify source terms and attribution before public visibility.",
            }
            for source, count in sorted(total_sources.items())
        ],
        "excluded_sources": [{"source_registry_id": "nisvr", "examples": 0, "status": "EXCLUDED"}],
    }
    (OUT / "source_licensing.json").write_text(
        json.dumps(licensing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    card = """---
language:
- ru
- en
license: other
task_categories:
- text-generation
pretty_name: AI-Su Evidence-Conditioned SFT v0.2.3
size_categories:
- 1K<n<10K
---

# AI-Su Evidence-Conditioned SFT v0.2.3

Private collaborator hand-off for AI-For-Energy research. This dataset trains the semantic four-key response contract (`decision`, `answer`, `evidence_refs`, `unsupported_claims`) used with a deterministic backend envelope.

## Contents

- `data/train.jsonl`: 4,711 examples.
- `data/validation.jsonl`: 40 leakage-separated internal-calibration examples.
- `response_contract.json`: model-visible schema.
- `dataset_audit.json`: schema, leakage and token-length gates.
- `source_licensing.json`: source-family redistribution blockers.
- `manifest.json`: immutable file hashes and counts.

Backend-only canonical IDs, evidence IDs, source-asset IDs, deterministic external envelopes, raw source files, machine paths and access tokens are excluded from this release copy. The local research archive retains full lineage.

## Intended use

Research on evidence-conditioned response synthesis for the Ile-Balkhash hydrology and hydropower domain. The model is not an authoritative source: retrieval, calculations, entity IDs and provenance remain backend responsibilities.

## Restrictions

This repository must remain private until every source family has an explicit redistribution decision. `license: other` does not grant rights to underlying source material. Association is not causality, missing data is not zero, and model output requires deterministic evidence validation.
"""
    (OUT / "README.md").write_text(card, encoding="utf-8")

    manifest = {
        "schema": "ai-energy-hf-dataset-release/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "version": "v0.2.3",
        "visibility": "private",
        "target": "TimurIshmurzinDS/AI-Su-dataset",
        "source_dataset_manifest_sha256": sha(SOURCE / "manifest.json"),
        "splits": splits,
        "files": {},
        "safety": {
            "raw_assets_included": False,
            "backend_machine_ids_in_data": False,
            "private_machine_paths": False,
            "access_tokens": False,
            "nisvr_examples": 0,
        },
    }
    for path in sorted(OUT.glob("*")):
        if path.is_file() and path.name != "manifest.json":
            manifest["files"][path.name] = {"sha256": sha(path), "bytes": path.stat().st_size}
    for path in sorted((OUT / "data").glob("*.jsonl")):
        relative = path.relative_to(OUT).as_posix()
        manifest["files"][relative] = {"sha256": sha(path), "bytes": path.stat().st_size}
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({"target": manifest["target"], "visibility": "private", "splits": splits, "safety": manifest["safety"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
