from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from huggingface_hub import HfApi, get_token, hf_hub_download


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PACKAGE = PROJECT_ROOT / "release" / "staging" / "hf-dataset"
DEFAULT_REPORT = PROJECT_ROOT / "release" / "hf_dataset_publication.json"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_local_env(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def require_release(package: Path) -> dict:
    manifest_path = package / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("visibility") != "private":
        raise RuntimeError("Dataset publication is restricted to a private repository")
    snapshot = manifest.get("deployment_snapshot") or {}
    if snapshot.get("restore_verification") != "VERIFIED":
        raise RuntimeError("Deployment snapshot restore verification is not VERIFIED")
    if (manifest.get("safety") or {}).get("access_tokens") is not False:
        raise RuntimeError("Release manifest does not confirm absence of access tokens")
    for relative_name, metadata in (manifest.get("files") or {}).items():
        file_path = package / relative_name
        if not file_path.is_file():
            raise RuntimeError(f"Release file is missing: {relative_name}")
        actual = sha256(file_path)
        if actual != metadata.get("sha256"):
            raise RuntimeError(f"Checksum mismatch: {relative_name}")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish the verified private AI-For-Energy dataset release")
    parser.add_argument("--package", type=Path, default=DEFAULT_PACKAGE)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify the existing private remote commit without uploading files.",
    )
    args = parser.parse_args()

    package = args.package.resolve()
    manifest = require_release(package)
    repo_id = str(manifest["target"])

    env = read_local_env(PROJECT_ROOT / ".env")
    token = (
        os.getenv("HF_TOKEN")
        or env.get("HF_TOKEN")
        or env.get("Hugging_face_token")
        or get_token()
    )
    if not token:
        raise RuntimeError("Hugging Face token is not configured")

    api = HfApi(token=token)
    api.create_repo(repo_id=repo_id, repo_type="dataset", private=True, exist_ok=True)
    commit = None
    if not args.verify_only:
        commit = api.upload_folder(
            repo_id=repo_id,
            repo_type="dataset",
            folder_path=str(package),
            commit_message=f"Publish AI-For-Energy dataset {manifest['version']} and verified deployment snapshot",
        )

    info = api.repo_info(repo_id=repo_id, repo_type="dataset", files_metadata=False)
    if not info.private:
        raise RuntimeError("Refusing successful status: repository is not private")
    remote_files = sorted(item.rfilename for item in info.siblings)
    expected_files = sorted(["manifest.json", *manifest["files"].keys()])
    missing = sorted(set(expected_files) - set(remote_files))
    if missing:
        raise RuntimeError(f"Remote repository is missing files: {missing}")

    downloaded_manifest = Path(
        hf_hub_download(
            repo_id=repo_id,
            repo_type="dataset",
            filename="manifest.json",
            revision=info.sha,
            token=token,
        )
    )
    local_manifest_sha = sha256(package / "manifest.json")
    remote_manifest_sha = sha256(downloaded_manifest)
    if local_manifest_sha != remote_manifest_sha:
        raise RuntimeError("Remote manifest checksum does not match the local release")

    source_bundle = "AI-For-Energy-source.zip"
    source_bundle_sha = None
    if source_bundle in manifest["files"]:
        downloaded_bundle = Path(
            hf_hub_download(
                repo_id=repo_id,
                repo_type="dataset",
                filename=source_bundle,
                revision=info.sha,
                token=token,
            )
        )
        source_bundle_sha = sha256(downloaded_bundle)
        if source_bundle_sha != manifest["files"][source_bundle]["sha256"]:
            raise RuntimeError("Remote source bundle checksum does not match the release")

    report = {
        "schema": "ai-energy-hf-publication/v1",
        "published_at": datetime.now(timezone.utc).isoformat(),
        "status": "VERIFIED",
        "repository": repo_id,
        "repository_type": "dataset",
        "private": bool(info.private),
        "commit_sha": info.sha,
        "commit_url": f"https://huggingface.co/datasets/{repo_id}/commit/{info.sha}",
        "remote_file_count": len(remote_files),
        "expected_files_present": True,
        "manifest_sha256": local_manifest_sha,
        "dataset_version": manifest["version"],
        "train_examples": manifest["splits"]["train"]["examples"],
        "validation_examples": manifest["splits"]["validation"]["examples"],
        "dwh_table_rows_sum": manifest["deployment_snapshot"]["dwh_table_rows_sum"],
        "graphdb_total_triples": manifest["deployment_snapshot"]["graphdb_total_triples"],
        "raw_assets_included": bool(manifest.get("safety", {}).get("raw_assets_included")),
        "private_source_files": int(manifest.get("private_source_archive", {}).get("files", 0)),
        "private_source_bytes": int(manifest.get("private_source_archive", {}).get("source_bytes", 0)),
        "package_bytes": sum(
            path.stat().st_size for path in package.rglob("*") if path.is_file()
        ),
        "source_bundle_sha256": source_bundle_sha,
    }
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
