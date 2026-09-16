"""Operator-only geometry import/review; never writes an AOI into canonical KG."""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .geometry_registry import MAX_SOURCE_BYTES, approve_geometry, ingest_source_geometry


def main() -> None:
    parser = argparse.ArgumentParser(description="Controlled source-backed EO geometry registration")
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="Store unapproved source polygon and provenance")
    ingest.add_argument("--file", type=Path, required=True)
    ingest.add_argument("--entity-iri", required=True)
    ingest.add_argument("--crs", required=True)
    ingest.add_argument("--source-url", required=True)
    ingest.add_argument("--identity-basis", required=True)
    ingest.add_argument("--source-asset-id")
    ingest.add_argument("--published-at")
    review = sub.add_parser("approve", help="Approve after independent source/identity review")
    review.add_argument("--geometry-id", required=True)
    review.add_argument("--reviewer", required=True)
    review.add_argument("--confirm-identity", action="store_true", required=True)
    args = parser.parse_args()
    if args.command == "ingest":
        if args.file.stat().st_size > MAX_SOURCE_BYTES:
            raise ValueError("GEOMETRY_SOURCE_SIZE_LIMIT")
        record = ingest_source_geometry(args.file.read_bytes(), entity_iri=args.entity_iri,
                                        input_crs=args.crs, source=args.source_url,
                                        identity_basis=args.identity_basis,
                                        source_asset_id=args.source_asset_id,
                                        published_at=args.published_at)
    else:
        record = approve_geometry(args.geometry_id, reviewer=args.reviewer,
                                  source_identity_checked=args.confirm_identity)
    print(json.dumps(asdict(record), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
