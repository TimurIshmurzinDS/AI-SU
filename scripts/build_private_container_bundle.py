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
import re
import shutil
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXCLUDED_PARTS = {
    ".git", ".env", "transfer", ".worktrees", "node_modules",
    ".venv", ".venv-qlora", ".pytest_cache", ".tmp", "__pycache__",
    ".superpowers", ".agents", ".codex", "~", ".cleanup-backups",
    ".pytest_tmp", ".runtime", ".test-tmp", "dist", "staging",
}
EXCLUDED_RUNTIME_PREFIXES = (
    "storage/",
    "AI-For-Energy-parser/storage/",
    "graphdb/import/",
    "qgis/data/generated/",
    "backend/data/processed/eo/",
    "data/derived_gis/",
    # Training caches and historical checkpoints are not required by the
    # production application.  Including them can silently inflate a private
    # deployment bundle by tens of gigabytes; an explicitly supplied
    # --model-release remains the supported way to ship a model artifact.
    "research/model-cache/",
    "research/checkpoints/",
    "research/datasets/",
    "research/runs/",
    "research/snapshots/",
    "research/experiments/",
    "research/diagnostics/",
    "research/releases/",
)
BUNDLE_FILES = {
    ROOT / "FULL_REVIEW_20_10_2026.MD": "FULL_REVIEW_20_10_2026.MD",
    ROOT / "docs" / "INSTALL_LINUX_RU.md": "INSTALL_LINUX_RU.md",
    ROOT / "scripts" / "bundle_start.ps1": "start.ps1",
    ROOT / "scripts" / "bundle_start.sh": "start.sh",
    ROOT / "scripts" / "bundle_deploy_linux.sh": "deploy-linux.sh",
    ROOT / "scripts" / "install_private_zips.py": "install-ai-su.py",
    ROOT / "scripts" / "verify_private_bundle.py": "verify.py",
    ROOT / "docs" / "private_bundle_README.md": "README.md",
}
PORTABLE_IMAGE_REFERENCE = "ai-su-app:local"
OPEN_WATER_ARCHIVE_DIRECTORY = "AI-Su-open-water-archive"
REQUIRED_OPEN_WATER_SCOPES = {
    "BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA",
}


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
    """Archive the current verified workspace without private/runtime assets.

    A private hand-off must contain the exact code that was tested, including
    deliberate uncommitted and newly generated publication files. Git history,
    credentials, virtual environments and mutable runtime stores stay out.
    """
    prefix = "AI-For-Energy/"
    included = 0
    with zipfile.ZipFile(
        target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6,
        allowZip64=True,
    ) as archive:
        for source in sorted(ROOT.rglob("*")):
            if not source.is_file() or source.is_symlink():
                continue
            relative = source.relative_to(ROOT)
            if set(relative.parts) & EXCLUDED_PARTS:
                continue
            normalized = relative.as_posix()
            is_runtime_data = normalized == "storage" or normalized.startswith(
                EXCLUDED_RUNTIME_PREFIXES
            )
            if is_runtime_data:
                continue
            archive.write(source, f"{prefix}{normalized}")
            included += 1
    return included


def _copy_tree(source: Path | None, target: Path) -> bool:
    if source is None:
        return False
    if not source.is_dir():
        raise RuntimeError(f"release asset directory is missing: {source}")
    shutil.copytree(source, target)
    return True


def _include_spatial_source_objects(snapshot: Path, *, source_root: Path = ROOT) -> int:
    """Carry the exact Raw objects needed to verify the shipped geometries."""
    bronze = snapshot / "runtime/AI-For-Energy-parser/storage/bronze"
    required = {}
    for path in (bronze / "spatial_representations").glob("spatial-*.json"):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item.get("validation_status") == "VALIDATED":
            required.setdefault(item["source_asset_id"], set()).update(
                [item["source_checksum"]] if item.get("source_checksum") else []
            )
    if not required:
        return 0
    sources = {}
    for path in (bronze / "manifests").rglob("*.json"):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item.get("asset_id") in required:
            previous = sources.get(item["asset_id"])
            if previous and previous.get("sha256") != item.get("sha256"):
                raise RuntimeError("Spatial source manifest has conflicting checksums")
            sources[item["asset_id"]] = item
    if set(sources) != set(required):
        raise RuntimeError("Spatial source manifests are missing from the dataset snapshot")
    manifest_path = snapshot / "ai-energy-deployment-snapshot.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    copied = set()
    for asset_id, item in sources.items():
        checksum = str(item.get("sha256") or "")
        if not re.fullmatch(r"[0-9a-f]{64}", checksum) or required[asset_id] - {checksum}:
            raise RuntimeError("Spatial source checksum disagrees with its validated geometry")
        object_root = source_root / "AI-For-Energy-parser/storage/bronze/objects" / checksum[:2] / checksum
        source = Path(item.get("stored_path") or "")
        if not source.is_file():
            source = next((p for p in sorted(object_root.glob("original.*")) if p.is_file()), source)
        if not source.is_file() or sha256(source) != checksum:
            raise RuntimeError(f"Spatial source object is missing or has a wrong checksum: {asset_id}")
        suffix = source.suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
            suffix = ".bin"
        target = bronze / "objects" / checksum[:2] / checksum / ("original" + suffix)
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        if sha256(target) != checksum:
            raise RuntimeError("Spatial source checksum mismatch after copying")
        relative = target.relative_to(snapshot).as_posix()
        manifest["files"][relative] = {"sha256": checksum, "bytes": target.stat().st_size}
        copied.add(relative)
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return len(copied)


def _copy_verified_open_water_archive(source: Path | None, target: Path) -> dict:
    """Copy only a finished, checksum-verified three-scope archive.

    Runtime rasters stay outside both the source ZIP and application image.
    The bundle-wide manifest protects the copied bytes during transfer, while
    each job publication independently binds its plan, result and masks.
    """
    if source is None:
        return {"included": False, "job_count": 0, "scopes": []}
    if not source.is_dir():
        raise RuntimeError(f"open-water archive directory is missing: {source}")
    if any(path.is_symlink() for path in source.rglob("*")):
        raise RuntimeError("open-water archive must not contain symbolic links")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from backend.eo.archive_jobs import load_published_result
    from backend.eo.full_extent import METHOD_VERSION

    jobs, scopes = [], set()
    for path in sorted(source.iterdir()):
        if not path.is_dir() or not path.name.startswith("open-s2-"):
            continue
        try:
            plan = json.loads((path / "plan.json").read_text(encoding="utf-8"))
            if plan["grid"].get("method_version") != METHOD_VERSION:
                raise RuntimeError(f"open-water archive has obsolete method: {path.name}")
            result = load_published_result(path, verify_masks=True)
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"open-water archive job is not verified: {path.name}") from exc
        if result.get("state") not in {"COMPLETE", "COMPLETED_WITH_GAPS"}:
            raise RuntimeError(f"open-water archive job is incomplete: {path.name}")
        scope = str((plan.get("provenance") or {}).get("scope") or "")
        if scope:
            scopes.add(scope)
        jobs.append(path.name)
    missing = REQUIRED_OPEN_WATER_SCOPES - scopes
    if not jobs or missing:
        raise RuntimeError(
            "open-water archive is missing verified scopes: " + ", ".join(sorted(missing))
        )
    shutil.copytree(source, target)
    # Audit the actual transferred copy, not a stale report or only source hashes.
    # A self-consistent manifest can still bind numerically incorrect JSON areas.
    from scripts.audit_open_water_products import audit_archive
    try:
        audit = audit_archive(target)
        if audit["verification_state"] != "PASS" or audit["temporal_state"] != "COMPLETE":
            raise ValueError("copied archive does not contain every planned monthly product")
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError("open-water archive numerical audit failed") from exc
    audit_path = target / "numerical-audit.json"
    audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"included": True, "job_count": len(jobs), "scopes": sorted(scopes),
            "numerical_audit": {"path": "numerical-audit.json", "sha256": sha256(audit_path),
                                "checked_months": audit["checked_months"],
                                "scientific_validation": audit["scientific_validation"]}}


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


def _build_current_app_image(reference: str, *, source_revision: str, build_id: str) -> None:
    """Build the portable application image from this exact workspace."""
    subprocess.run([
        "docker", "build", "--target", "ai-su-app",
        "--build-arg", f"APP_BUILD_SHA={source_revision}",
        "--build-arg", f"APP_BUILD_ID={build_id}",
        "--tag", reference, ".",
    ], cwd=ROOT, check=True)


def _save_dependency_images(target: Path, *, env_file: Path | None,
                            app_reference: str) -> list[str]:
    """Export the actual Compose infrastructure images with the application."""
    command = ["docker", "compose", "--file", str(ROOT / "docker-compose.yml")]
    if env_file is not None:
        command += ["--env-file", str(env_file)]
    command += ["--profile", "core", "--profile", "full", "--profile", "cloudflare",
                "config", "--images"]
    environment = {**os.environ, "AI_SU_IMAGE": app_reference}
    result = subprocess.run(command, cwd=ROOT, env=environment, check=True,
                            text=True, capture_output=True)
    images = sorted(set(result.stdout.splitlines()) - {
        "", app_reference, PORTABLE_IMAGE_REFERENCE, "ai-su-local:local",
    })
    if not images:
        raise RuntimeError("Compose returned no infrastructure images to export")
    subprocess.run(["docker", "image", "save", "--output", str(target), *images], check=True)
    return images


def _copy_model_package(adapter: Path, base: Path | None, target: Path) -> None:
    if not (adapter / "adapter_model.safetensors").is_file():
        raise RuntimeError("Local model adapter weights are missing")
    if base is not None and not (base / "config.json").is_file():
        raise RuntimeError("Local model base config is missing")
    shutil.copytree(adapter, target)
    if base is not None:
        shutil.copytree(base, target / "base")


def dry_run_report() -> dict:
    return {
        "schema": "ai-su-private-container-bundle/v1",
        "visibility": "private",
        "source_archive": "AI-For-Energy-source.zip",
        "private_env": {"included": False, "values_recorded": False},
        "dataset": {"separate_hf_asset": True, "included": False},
        "open_water_archive": {
            "included": False,
            "path": OPEN_WATER_ARCHIVE_DIRECTORY,
            "mount_read_only": True,
        },
        "model": {"separate_hf_asset": True, "included": False},
        "container_image": {
            "included": False,
            "format": "docker-archive",
            "reference": PORTABLE_IMAGE_REFERENCE,
            "built_from_current_workspace": False,
        },
        "dependency_images": {"included": False, "references": []},
        "checksums": "sha256",
        "portable_launchers": ["install-ai-su.py", "start.ps1", "start.sh", "deploy-linux.sh"],
        "verifier": "verify.py",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the private AI-SU transfer bundle")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--env-file", type=Path)
    parser.add_argument("--dataset-package", type=Path)
    parser.add_argument(
        "--open-water-archive", type=Path,
        help="verified full_extent directory; copied as a separate read-only runtime asset",
    )
    parser.add_argument("--model-release", type=Path)
    parser.add_argument("--base-model", type=Path)
    parser.add_argument("--include-local-image", action="store_true")
    parser.add_argument("--include-image", action="store_true")
    parser.add_argument(
        "--build-image", action="store_true",
        help="build the app image from the current workspace before exporting it",
    )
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
    source_revision = _git("rev-parse", "HEAD")
    source_dirty = bool(_git("status", "--porcelain"))
    if args.build_image:
        _build_current_app_image(
            args.image, source_revision=source_revision, build_id=f"private-{stamp}",
        )
        args.include_image = True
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
    spatial_source_objects = _include_spatial_source_objects(
        output / "AI-Su-dataset/deployment_snapshot",
    ) if dataset_included else 0
    open_water_archive = _copy_verified_open_water_archive(
        args.open_water_archive.resolve() if args.open_water_archive else None,
        output / OPEN_WATER_ARCHIVE_DIRECTORY,
    )
    model_included = bool(args.model_release)
    if args.base_model and not args.model_release:
        raise SystemExit("--base-model requires --model-release")
    if model_included:
        _copy_model_package(args.model_release.resolve(), args.base_model.resolve() if args.base_model else None, output / "AI-Su-model-8b-v0.3.0")
    if args.include_local_image:
        if not args.base_model:
            raise SystemExit("--include-local-image requires --base-model")
        subprocess.run(["docker", "image", "save", "--output", str(output / "ai-su-local.docker.tar"), "ai-su-local:local"], check=True)
    image_target = output / "ai-su-app.docker.tar"
    dependency_images = []
    if args.include_image:
        _save_image_archive(args.image, image_target)
        dependency_images = _save_dependency_images(
            output / "ai-su-dependencies.docker.tar",
            env_file=args.env_file.resolve() if args.env_file else None,
            app_reference=args.image,
        )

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
        "source_revision": source_revision,
        "source_dirty": source_dirty,
        "source_tracked_files": tracked_count,
        "private_env": {
            "included": env_included,
            "values_recorded": False,
            "path": ".env" if env_included else None,
        },
        "dataset": {"separate_hf_asset": True, "included": dataset_included,
                    "spatial_source_objects": spatial_source_objects},
        "open_water_archive": {
            **open_water_archive,
            "path": OPEN_WATER_ARCHIVE_DIRECTORY,
            "mount_read_only": True,
        },
        "model": {"separate_hf_asset": True, "included": model_included},
        "container_image": {
            "included": image_target.is_file(), "format": "docker-archive",
            "reference": PORTABLE_IMAGE_REFERENCE,
            "source_reference": args.image,
            "built_from_current_workspace": args.build_image,
        },
        "dependency_images": {"included": bool(dependency_images),
                              "references": dependency_images},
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
        "open_water_archive_included": open_water_archive["included"],
        "model_included": model_included, "container_image_included": image_target.is_file(),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
