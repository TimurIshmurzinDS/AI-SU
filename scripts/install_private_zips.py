#!/usr/bin/env python3
"""Verify and install the two AI-SU transfer ZIPs from separate drives."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath


CHUNK_SIZE = 1024 * 1024
PROJECT_ARCHIVE_NAME = "AI-SU_21_10_2026_PROJECT.zip"
MODEL_ARCHIVE_NAME = "AI-SU_21_10_2026_AISU_LOCAL.zip"


def _safe_member_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if (
        not name
        or "\\" in name
        or ":" in name
        or path.is_absolute()
        or any(part in {"", ".", ".."} for part in path.parts)
    ):
        raise ValueError(f"unsafe archive path: {name}")
    return path


def verify_sidecar(archive_path: Path) -> None:
    sidecar = archive_path.with_name(archive_path.name + ".sha256")
    fields = sidecar.read_text(encoding="ascii").strip().split(maxsplit=1)
    if len(fields) != 2 or fields[1].lstrip("*") != archive_path.name:
        raise ValueError(f"invalid SHA-256 sidecar: {sidecar}")
    expected = fields[0].lower()
    if len(expected) != 64 or any(char not in "0123456789abcdef" for char in expected):
        raise ValueError(f"invalid SHA-256 digest in sidecar: {sidecar}")
    digest = hashlib.sha256()
    with archive_path.open("rb") as stream:
        while chunk := stream.read(CHUNK_SIZE):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA256 archive mismatch: {archive_path.name}")


def extract_verified_archive(archive_path: Path, destination: Path, manifest_name: str) -> str:
    """Extract only manifested regular files; verify bytes and hashes in-flight.

    Returns the common top-level bundle directory encoded in the ZIP.
    """
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        names = [info.filename for info in infos]
        if len(names) != len(set(names)):
            raise ValueError(f"duplicate ZIP member in {archive_path}")
        parsed = [_safe_member_path(name) for name in names]
        roots = {path.parts[0] for path in parsed if path.parts}
        if len(roots) != 1:
            raise ValueError(f"expected one bundle root in {archive_path}")
        root = roots.pop()
        manifest_member = f"{root}/{manifest_name}"
        if manifest_member not in names:
            raise ValueError(f"missing {manifest_name} in {archive_path}")
        manifest = json.loads(archive.read(manifest_member).decode("utf-8"))
        expected = manifest.get("files")
        if not isinstance(expected, dict) or not expected:
            raise ValueError(f"invalid {manifest_name} in {archive_path}")
        expected_members = {f"{root}/{name}" for name in expected}
        actual_members = set(names) - {manifest_member}
        if actual_members != expected_members:
            raise ValueError(f"archive contents do not match {manifest_name}")

        by_name = {info.filename: info for info in infos}
        for relative, metadata in expected.items():
            if (
                not isinstance(metadata, dict)
                or type(metadata.get("bytes")) is not int
                or metadata["bytes"] < 0
                or not isinstance(metadata.get("sha256"), str)
            ):
                raise ValueError(f"invalid file metadata in {manifest_name}: {relative}")
            rel_path = _safe_member_path(relative)
            if len(rel_path.parts) == 0:
                raise ValueError(f"unsafe archive path: {relative}")
            member = f"{root}/{relative}"
            info = by_name[member]
            unix_mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(unix_mode) or info.is_dir():
                raise ValueError(f"non-regular file in archive: {relative}")
            target = destination.joinpath(*rel_path.parts)
            if not target.resolve().is_relative_to(destination):
                raise ValueError(f"unsafe archive path: {relative}")
            if target.exists():
                raise FileExistsError(f"refusing to overwrite existing file: {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            digest = hashlib.sha256()
            written = 0
            staged = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb", dir=target.parent, prefix=f".{target.name}.", suffix=".partial", delete=False
                ) as output, archive.open(info) as source:
                    staged = Path(output.name)
                    while chunk := source.read(CHUNK_SIZE):
                        output.write(chunk)
                        digest.update(chunk)
                        written += len(chunk)
                if written != metadata.get("bytes"):
                    raise ValueError(f"SIZE:{relative}")
                if digest.hexdigest() != metadata.get("sha256"):
                    raise ValueError(f"SHA256:{relative}")
                staged.replace(target)
            except BaseException:
                if staged is not None:
                    staged.unlink(missing_ok=True)
                raise
    return root


def install_archives(project_zip: Path, model_zip: Path, target: Path, *, deploy: bool = True) -> Path:
    target = target.resolve()
    if deploy and os.geteuid() != 0:
        raise PermissionError("run the installer with sudo so Docker and NVIDIA can be configured")
    if target.exists():
        raise FileExistsError(f"installation target already exists: {target}")
    verify_sidecar(project_zip)
    verify_sidecar(model_zip)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".ai-su-install-", dir=target.parent) as temporary:
        staged = Path(temporary) / "bundle"
        staged.mkdir()
        project_root = extract_verified_archive(project_zip, staged, "bundle-manifest.json")
        model_root = extract_verified_archive(model_zip, staged, "model-manifest.json")
        if project_root != model_root:
            raise ValueError(f"project/model archive roots differ: {project_root} vs {model_root}")
        if not (staged / "deploy-linux.sh").is_file():
            raise ValueError("verified project ZIP does not contain deploy-linux.sh")
        if not (staged / "ai-su-local.docker.tar").is_file():
            raise ValueError("verified model ZIP does not contain ai-su-local.docker.tar")
        staged.replace(target)
    if deploy:
        subprocess.run(["bash", str(target / "deploy-linux.sh"), "--local-demo"], cwd=target, check=True)
    return target


def discover_model_archive(mount_roots: list[Path]) -> Path:
    model_candidates = set()
    for root in mount_roots:
        if root.is_dir():
            model_candidates.update(path.resolve() for path in root.rglob(MODEL_ARCHIVE_NAME) if path.is_file())
    if len(model_candidates) != 1:
        found = ", ".join(str(path) for path in sorted(model_candidates)) or "none"
        raise FileNotFoundError(
            f"expected exactly one mounted {MODEL_ARCHIVE_NAME}; found: {found}"
        )
    return next(iter(model_candidates))


def discover_archives(installer_path: Path, mount_roots: list[Path]) -> tuple[Path, Path]:
    """Find the project ZIP beside this helper and the model ZIP on a mounted USB."""
    project = installer_path.resolve().parent / PROJECT_ARCHIVE_NAME
    if not project.is_file():
        raise FileNotFoundError(f"put {PROJECT_ARCHIVE_NAME} beside install-ai-su.py")
    return project, discover_model_archive(mount_roots)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-zip", type=Path, help="main project ZIP; defaults to the ZIP beside this helper")
    parser.add_argument("--model-zip", type=Path, help="AI-SU Local ZIP; defaults to the single matching ZIP on mounted USB drives")
    parser.add_argument("--target", type=Path, default=Path("/opt/ai-su"), help="empty installation directory (default: /opt/ai-su)")
    parser.add_argument("--prepare-only", action="store_true", help="extract and verify both ZIPs without starting Docker")
    args = parser.parse_args()
    try:
        if args.project_zip is None or args.model_zip is None:
            user = os.environ.get("SUDO_USER") or os.environ.get("USER") or ""
            roots = [Path("/media") / user, Path("/run/media") / user]
            if args.project_zip is None:
                args.project_zip = Path(__file__).resolve().parent / PROJECT_ARCHIVE_NAME
                if not args.project_zip.is_file():
                    raise FileNotFoundError(f"put {PROJECT_ARCHIVE_NAME} beside install-ai-su.py")
            if args.model_zip is None:
                args.model_zip = discover_model_archive(roots)
        target = install_archives(
            args.project_zip.resolve(), args.model_zip.resolve(), args.target,
            deploy=not args.prepare_only,
        )
    except (OSError, ValueError, zipfile.BadZipFile, json.JSONDecodeError, subprocess.CalledProcessError) as exc:
        print(f"AI-SU installation failed: {exc}", file=sys.stderr)
        return 1
    print(f"AI-SU installed at {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
