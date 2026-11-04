"""Verify every declared file in an AI-SU private transfer bundle."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify an AI-SU private bundle")
    parser.add_argument("bundle", nargs="?", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--manifest", default="bundle-manifest.json")
    args = parser.parse_args()
    root = args.bundle.resolve()
    manifest_path = root / args.manifest
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    failures: list[str] = []
    verified_bytes = 0
    for relative, expected in manifest.get("files", {}).items():
        path = root / relative
        if not path.is_file():
            failures.append(f"MISSING:{relative}")
            continue
        size = path.stat().st_size
        verified_bytes += size
        if size != expected["bytes"]:
            failures.append(f"SIZE:{relative}")
            continue
        if sha256(path) != expected["sha256"]:
            failures.append(f"SHA256:{relative}")
    report = {
        "status": "PASS" if not failures else "FAIL",
        "bundle": str(root),
        "source_revision": manifest.get("source_revision"),
        "verified_files": len(manifest.get("files", {})) - len(failures),
        "verified_bytes": verified_bytes,
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
