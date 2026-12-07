"""Download the AI-SU runtime data and container bundle from Hugging Face.

Usage:
    HF_TOKEN=<your_token> python scripts/download_hf_dataset.py
    HF_TOKEN=<your_token> python scripts/download_hf_dataset.py --dest ./dataset --include-containers
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REPO = "TimurIshmurzinDS/AI-Su-dataset"
DEFAULT_DEST = ROOT / "dataset"


def main() -> int:
    parser = argparse.ArgumentParser(description="Download AI-SU runtime dataset & containers from Hugging Face")
    parser.add_argument("--repo", default=os.getenv("HF_DATASET_REPO", DEFAULT_REPO))
    parser.add_argument("--dest", type=Path, default=DEFAULT_DEST)
    parser.add_argument(
        "--include-containers",
        action="store_true",
        help="Also download prebuilt Docker container archives from containers/.",
    )
    parser.add_argument(
        "--load-containers",
        action="store_true",
        help="Run 'docker load' on downloaded container tarballs after download.",
    )
    args = parser.parse_args()

    token = os.getenv("HF_TOKEN")
    if not token:
        print("ERROR: HF_TOKEN environment variable is required to access the private HF dataset.", file=sys.stderr)
        return 1

    allow_patterns = [
        "manifest.json",
        "README.md",
        "deployment_snapshot/**",
        "data_context/**",
        "weather_ml/**",
        "dwh_marts/**",
        "hydropower_potential/**",
        "forecast/**",
        "qgis/**",
    ]
    if args.include_containers or args.load_containers:
        allow_patterns.append("containers/**")

    dest = args.dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    print(f"Downloading {args.repo} -> {dest} ...")
    snapshot_download(
        repo_id=args.repo,
        repo_type="dataset",
        local_dir=str(dest),
        token=token,
        allow_patterns=allow_patterns,
    )
    print("Download complete.")

    if args.load_containers:
        containers_dir = dest / "containers"
        for archive in sorted(containers_dir.glob("*.tar*")):
            print(f"Loading Docker image archive: {archive.name} ...")
            subprocess.run(["docker", "load", "-i", str(archive)], check=True)
        print("All container images loaded.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
