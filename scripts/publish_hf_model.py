"""Validate and publish the private immutable AI-Su PEFT release."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import dotenv_values
from huggingface_hub import HfApi, get_token


ROOT = Path(__file__).resolve().parents[1]
RELEASE = ROOT / "research" / "releases" / "AI-Su-model-8b-v0.3.0"
REPORT = ROOT / "release" / "hf_model_publication.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish or verify the private AI-SU model release")
    parser.add_argument("--release", type=Path, default=RELEASE)
    parser.add_argument("--report", type=Path, default=REPORT)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    release = args.release.resolve()
    env = dotenv_values(ROOT / ".env")
    token = (
        os.getenv("HF_TOKEN", "").strip()
        or str(env.get("HF_TOKEN") or "").strip()
        or str(env.get("Hugging_face_token") or "").strip()
        or str(get_token() or "").strip()
    )
    if not token:
        raise SystemExit("HF token is not configured")
    manifest = json.loads((release / "release_manifest.json").read_text("utf-8"))
    repo_id = str(manifest["repository"])
    if manifest.get("visibility") != "private":
        raise SystemExit("Model release must remain private")

    mismatches = []
    for relative, expected in manifest["files"].items():
        path = release / relative
        actual = sha256(path) if path.is_file() else None
        if actual != expected:
            mismatches.append({"path": relative, "expected": expected, "actual": actual})
    if mismatches:
        raise SystemExit("Model manifest mismatch: " + json.dumps(mismatches))

    api = HfApi(token=token)
    api.create_repo(repo_id=repo_id, repo_type="model", private=True, exist_ok=True)
    commit = None
    if not args.verify_only:
        commit = api.upload_folder(
            repo_id=repo_id,
            repo_type="model",
            folder_path=str(release),
            commit_message="Publish AI-SU v0.3.0 production integration metadata",
        )
    info = api.repo_info(repo_id=repo_id, repo_type="model", files_metadata=True)
    remote_files = {item.rfilename for item in info.siblings}
    missing_remote = sorted(set(manifest["files"]) - remote_files)
    adapter_remote = next(
        item for item in info.siblings if item.rfilename == "adapter_model.safetensors"
    )
    remote_adapter_sha = getattr(adapter_remote.lfs, "sha256", None)
    expected_adapter_sha = manifest["files"]["adapter_model.safetensors"]
    if not info.private or missing_remote or remote_adapter_sha != expected_adapter_sha:
        raise SystemExit(
            "HF verification failed: "
            f"private={info.private}, missing={missing_remote}, "
            f"adapter_sha_match={remote_adapter_sha == expected_adapter_sha}"
        )

    report = {
        "schema": "ai-su-hf-model-publication/v1",
        "published_at": datetime.now(timezone.utc).isoformat(),
        "repository": repo_id,
        "private": bool(info.private),
        "revision": info.sha,
        "commit_url": str(commit.commit_url) if commit else None,
        "verified_files": len(manifest["files"]),
        "adapter_sha256": expected_adapter_sha,
        "remote_adapter_sha256_verified": True,
        "production_integration": manifest["production_integration"],
        "status": "PASS",
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
