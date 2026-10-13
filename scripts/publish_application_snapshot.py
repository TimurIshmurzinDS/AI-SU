"""Publish the current measured application state without running ingestion.

This entry point is for a completed projection/closure step that changed a
served DWH, graph, GIS, or EO layer after the most recent ingestion job.  It
never mutates evidence stores; it only measures them and atomically replaces
the generated application snapshot consumed by ``/api/data/snapshot``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.data_snapshot import collect_counts, publish_snapshot, read_snapshot  # noqa: E402


def publish_current(job_id: str | int | None = None) -> dict:
    previous = read_snapshot()
    before = previous.get("stores") or {}
    measured = collect_counts()
    if before == measured and previous.get("snapshot_id"):
        return previous
    effective_job_id = (
        job_id
        if job_id is not None
        else previous.get("latest_ingestion_job_id") or "manual-projection"
    )
    return publish_snapshot(effective_job_id, before, measured)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Measure and publish the current application data snapshot."
    )
    parser.add_argument(
        "--job-id",
        type=str,
        help="Related ingestion/projection job ID; defaults to the previous job ID.",
    )
    args = parser.parse_args()
    payload = publish_current(args.job_id)
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
