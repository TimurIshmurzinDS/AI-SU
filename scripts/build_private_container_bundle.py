"""Build a private, checksum-addressed AI-SU transfer directory.

Unlike public release tooling, this command may copy the owner's private
``.env`` when explicitly supplied. Secret values are never printed or placed
in the manifest, and the source archive always excludes Git metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {".git", ".env", "transfer", ".worktrees", "node_modules"}
EXCLUDED_RUNTIME_PREFIXES = ("storage/", "AI-For-Energy-parser/storage/")
BUNDLE_FILES = {
    ROOT / "scripts" / "bundle_start.ps1": "start.ps1",
    ROOT / "scripts" / "bundle_start.sh": "start.sh",
    ROOT / "scripts" / "bundle_deploy_linux.sh": "deploy-linux.sh",
    ROOT / "scripts" / "verify_private_bundle.py": "verify.py",
    ROOT / "docs" / "private_bundle_README.md": "README.md",
}
PORTABLE_IMAGE_REFERENCE = "ai-su-app:local"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, text=True, capture_output=True
    ).stdout.strip()


def _source_archive(target: Path) -> int:
    """Archive the immutable HEAD tree without private or runtime assets.

    Reading files from the worktree made an otherwise revision-addressed bundle
    depend on unrelated local edits.  ``git archive`` gives us the exact bytes
    from HEAD; the second pass keeps the established source-only exclusions.
    """

    prefix = "AI-For-Energy/"
    included = 0
    with tempfile.TemporaryDirectory(prefix="ai-su-source-", dir=target.parent) as temp_dir:
        full_archive = Path(temp_dir) / "head.zip"
        subprocess.run(
            [
                "git",
                "archive",
                "--format=zip",
                f"--prefix={prefix}",
                f"--output={full_archive}",
                "HEAD",
            ],
            cwd=ROOT,
            check=True,
        )
        with (
            zipfile.ZipFile(full_archive, "r") as source,
            zipfile.ZipFile(
                target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6
            ) as archive,
        ):
            for item in source.infolist():
                if item.is_dir() or not item.filename.startswith(prefix):
                    continue
                relative = item.filename.removeprefix(prefix)
                normalized = Path(relative).as_posix()
                is_runtime_data = normalized == "storage" or normalized.startswith(
                    EXCLUDED_RUNTIME_PREFIXES
                )
                if is_runtime_data or (set(Path(relative).parts) & EXCLUDED_PARTS):
                    continue
                with source.open(item) as reader, archive.open(item, "w", force_zip64=True) as writer:
                    shutil.copyfileobj(reader, writer, length=1024 * 1024)
                included += 1
    return included


def _copy_tree(source: Path | None, target: Path) -> bool:
    if source is None:
        return False
    if not source.is_dir():
        raise RuntimeError(f"release asset directory is missing: {source}")
    shutil.copytree(source, target)
    return True


def _save_image_archive(source_reference: str, target: Path) -> None:
    commands = []
    if source_reference != PORTABLE_IMAGE_REFERENCE:
        commands.append([
            "docker", "image", "tag", source_reference, PORTABLE_IMAGE_REFERENCE,
        ])
    commands.append([
        "docker", "image", "save", "--output", str(target), PORTABLE_IMAGE_REFERENCE,
    ])
    for command in commands:
        completed = subprocess.run(command, check=False)
        if completed.returncode:
            raise SystemExit(
                "docker image export failed; start Docker and build the image first"
            )


def dry_run_report() -> dict:
    return {
        "schema": "ai-su-private-container-bundle/v1",
        "visibility": "private",
        "source_archive": "AI-For-Energy-source.zip",
        "private_env": {"included": False, "values_recorded": False},
        "dataset": {"separate_hf_asset": True, "included": False},
        "model": {"separate_hf_asset": True, "included": False},
        "container_image": {
            "included": False,
            "format": "docker-archive",
            "reference": PORTABLE_IMAGE_REFERENCE,
        },
        "checksums": "sha256",
        "portable_launchers": ["start.ps1", "start.sh", "deploy-linux.sh"],
        "verifier": "verify.py",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the private AI-SU transfer bundle")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--dataset-package", type=Path)
    parser.add_argument("--model-release", type=Path)
    parser.add_argument("--include-image", action="store_true")
    parser.add_argument("--image", default="ai-su-app:local")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps(dry_run_report(), ensure_ascii=False, indent=2))
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = (args.output or ROOT / "transfer" / f"ai-su-private-{stamp}").resolve()
    if output.exists():
        raise SystemExit(f"refusing to overwrite existing bundle: {output}")
    output.mkdir(parents=True)

    archive = output / "AI-For-Energy-source.zip"
    tracked_count = _source_archive(archive)
    env_target = output / ".env"
    env_included = False
    if args.env_file:
        source_env = args.env_file.resolve()
        if not source_env.is_file():
            raise SystemExit(f"private environment file is missing: {source_env}")
        shutil.copyfile(source_env, env_target)
        os.chmod(env_target, 0o600)
        env_included = True

    dataset_included = _copy_tree(
        args.dataset_package.resolve() if args.dataset_package else None,
        output / "AI-Su-dataset",
    )
    model_included = _copy_tree(
        args.model_release.resolve() if args.model_release else None,
        output / "AI-Su-model-8b-v0.3.0",
    )
    image_target = output / "ai-su-app.docker.tar"
    if args.include_image:
        _save_image_archive(args.image, image_target)

    for source, relative in BUNDLE_FILES.items():
        if not source.is_file():
            raise SystemExit(f"bundle support file is missing: {source}")
        shutil.copy2(source, output / relative)
    os.chmod(output / "start.sh", 0o755)
    os.chmod(output / "deploy-linux.sh", 0o755)

    files = {}
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "bundle-manifest.json":
            relative = path.relative_to(output).as_posix()
            files[relative] = {"sha256": sha256(path), "bytes": path.stat().st_size}
    manifest = {
        **dry_run_report(),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_revision": _git("rev-parse", "HEAD"),
        "source_dirty": bool(_git("status", "--porcelain")),
        "source_tracked_files": tracked_count,
        "private_env": {
            "included": env_included,
            "values_recorded": False,
            "path": ".env" if env_included else None,
        },
        "dataset": {"separate_hf_asset": True, "included": dataset_included},
        "model": {"separate_hf_asset": True, "included": model_included},
        "container_image": {
            "included": image_target.is_file(), "format": "docker-archive",
            "reference": PORTABLE_IMAGE_REFERENCE,
            "source_reference": args.image,
        },
        "files": files,
        "start": {
            "windows": r".\start.ps1 -Profile core",
            "ubuntu": "./start.sh --profile core",
            "windows_live_data": r".\start.ps1 -Profile core -LiveData",
            "ubuntu_live_data": "./start.sh --profile core --live-data",
            "ubuntu_cloudflare": "./start.sh --profile core --cloudflare",
            "ubuntu_root_full": "./deploy-linux.sh",
        },
    }
    (output / "bundle-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "status": "PASS", "output": str(output), "files": len(files),
        "private_env_included": env_included, "dataset_included": dataset_included,
        "model_included": model_included, "container_image_included": image_target.is_file(),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
