"""Create the gated final v0.1 manifest without rebuilding downstream datasets."""
from __future__ import annotations

import json
from pathlib import Path

from research.snapshot import verify_manifest, write_manifest


def main() -> int:
    path = Path("research/snapshots/v0.1-final/manifest.json")
    payload = write_manifest(path, version="v0.1")
    errors = verify_manifest(payload)
    print(json.dumps({
        "snapshot_id": payload["snapshot_id"],
        "manifest": str(path),
        "artifact_files": sum(len(rows) for rows in payload["artifacts"].values()),
        "verification_errors": errors,
    }, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
