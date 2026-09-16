"""Publish a measured partial/full source wave from completed crawler manifests.

Usage: python -m scripts.publish_source_wave A
Only successful, source-matched Raw SourceAssets count as acquired; downstream
normalization remains unverified unless another job supplies its own evidence.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from backend.agent_hub.db import create_run, finish_run, insert_report
from backend.data_snapshot import _deltas, collect_counts, publish_snapshot, read_snapshot
from backend.source_inventory import source_inventory


ROOT = Path(__file__).resolve().parents[1]
CRAWL_RUNS = ROOT / "AI-For-Energy-parser" / "storage" / "crawl" / "runs"
MANIFESTS = ROOT / "AI-For-Energy-parser" / "storage" / "bronze" / "manifests"


def _latest_crawl(name: str) -> dict | None:
    candidates = []
    for path in CRAWL_RUNS.glob("crawl_*/manifest.json"):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if document.get("source_name") == name and document.get("finished_at"):
            candidates.append(document)
    return max(candidates, key=lambda item: item["finished_at"]) if candidates else None


def _acquired_in_crawl(name: str, crawl: dict | None) -> int:
    if not crawl:
        return 0
    urls = {item.get("url") for item in crawl.get("resources", [])}
    found = set()
    for path in MANIFESTS.rglob("*.json"):
        try:
            asset = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        profile = ((asset.get("metadata") or {}).get("discovery_metadata") or {}).get("source_profile")
        if profile == name and asset.get("source_url") in urls:
            found.add(asset.get("asset_id"))
    return len(found)


def publish(wave: str) -> dict:
    wave = wave.upper()
    sources = [item for item in source_inventory() if item["wave"] == wave]
    if not sources:
        raise ValueError("UNKNOWN_SOURCE_WAVE")
    before = (read_snapshot().get("stores") or collect_counts())
    source_results = []
    for item in sources:
        connector = item.get("adapter") or ""
        crawl_name = connector.removeprefix("web_registry:") if connector.startswith("web_registry:") else None
        crawl = _latest_crawl(crawl_name) if crawl_name else None
        acquired = _acquired_in_crawl(crawl_name, crawl) if crawl_name else 0
        state = "LATEST_CRAWL_RAW_PRESENT" if acquired else "EXISTING_RAW" if item.get("asset_count") else "NOT_VERIFIED"
        source_results.append({
            "source_id": item["source_id"], "adapter": item.get("adapter"),
            "crawl_run_id": (crawl or {}).get("run_id"),
            "raw_assets_acquired_in_latest_crawl": acquired,
            "raw_assets_total": item.get("asset_count"),
            "normalized_records": item.get("normalized_records"),
            "canonical_facts": item.get("canonical_facts"),
            "state": state,
        })
    after = collect_counts()
    deltas = _deltas(before, after)
    job_id = create_run("source_wave", f"source-wave {wave}")
    snapshot = publish_snapshot(job_id, before, after)
    completed = all((item.get("canonical_facts") or 0) > 0 for item in source_results)
    status = "completed" if completed else "partial"
    report = insert_report(
        report_type="ingestion", title=f"Source wave {wave} acquisition job {job_id}",
        summary=f"Wave {wave}: {sum(item['state'] != 'NOT_VERIFIED' for item in source_results)}/{len(sources)} sources have Raw assets; "
                f"{sum((item.get('canonical_facts') or 0) > 0 for item in source_results)}/{len(sources)} have canonical facts",
        content_markdown="\n".join([
            f"# Source wave {wave} acquisition", "",
            f"Job: {job_id}", f"Status: {status}",
            f"Snapshot: {snapshot['snapshot_id']}",
            "", "## Sources", "",
            *(f"- {item['source_id']}: {item['state']}; latest crawl={item['crawl_run_id'] or 'none'}; acquired assets={item['raw_assets_acquired_in_latest_crawl']}; normalized records={item['normalized_records']}; canonical facts={item['canonical_facts']}"
              for item in source_results),
            "", "## Measured cross-store deltas", "",
            *(f"- {key}: {value if value is not None else 'unverified'}" for key, value in deltas.items()),
        ]),
        content_json={"job_id": job_id, "wave": wave, "status": status,
                      "source_results": source_results, "deltas": deltas,
                      "snapshot_id": snapshot["snapshot_id"],
                      "finished_at": datetime.now(timezone.utc).isoformat()},
        agent_name="Ingestion Orchestrator", provider="deterministic", model=None,
        trigger_type="source_wave", status=status,
        source_refs=[{"type": "source", "source_id": item["source_id"]} for item in source_results],
        metrics={"deltas": deltas, "snapshot_id": snapshot["snapshot_id"]},
        created_by_user_id=None,
    )
    finish_run(job_id, status=status, returncode=0 if completed else 2,
               report_id=report["id"], metrics={"wave": wave, "sources": source_results,
                                                  "deltas": deltas, "snapshot_id": snapshot["snapshot_id"]})
    return {"job_id": job_id, "report_id": report["id"], "status": status,
            "snapshot_id": snapshot["snapshot_id"], "deltas": deltas}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(publish(sys.argv[1]), ensure_ascii=False, indent=2))
