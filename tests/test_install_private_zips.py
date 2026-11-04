import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from scripts.install_private_zips import (
    discover_archives,
    extract_verified_archive,
    install_archives,
    verify_sidecar,
)


def _manifest_entry(data: bytes) -> dict:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _make_archive(path: Path, manifest_name: str, payload: dict[str, bytes]) -> None:
    manifest = {"files": {name: _manifest_entry(data) for name, data in payload.items()}}
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
        root = "ai-su-private-test"
        for name, data in payload.items():
            archive.writestr(f"{root}/{name}", data)
        archive.writestr(f"{root}/{manifest_name}", json.dumps(manifest))


def _write_sidecar(path: Path) -> None:
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")


def test_extracts_and_verifies_archive_into_bundle_root(tmp_path):
    archive = tmp_path / "project.zip"
    _make_archive(archive, "bundle-manifest.json", {"start.sh": b"#!/bin/sh\n"})
    target = tmp_path / "installed"

    extract_verified_archive(archive, target, "bundle-manifest.json")

    assert (target / "start.sh").read_bytes() == b"#!/bin/sh\n"


def test_rejects_checksum_mismatch_without_leaving_corrupt_file(tmp_path):
    archive = tmp_path / "model.zip"
    manifest = {"files": {"weights.bin": {
        "bytes": len(b"tampered"), "sha256": hashlib.sha256(b"actual").hexdigest(),
    }}}
    with zipfile.ZipFile(archive, "w") as zipped:
        zipped.writestr("ai-su-private-test/weights.bin", b"tampered")
        zipped.writestr("ai-su-private-test/model-manifest.json", json.dumps(manifest))
    target = tmp_path / "installed"

    with pytest.raises(ValueError, match="SHA256:weights.bin"):
        extract_verified_archive(archive, target, "model-manifest.json")

    assert not (target / "weights.bin").exists()


def test_rejects_path_traversal_entry(tmp_path):
    archive = tmp_path / "unsafe.zip"
    _make_archive(archive, "bundle-manifest.json", {"../outside.txt": b"unsafe"})

    with pytest.raises(ValueError, match="unsafe archive path"):
        extract_verified_archive(archive, tmp_path / "installed", "bundle-manifest.json")


def test_discovers_two_archives_on_separate_mounted_drives(tmp_path):
    project_drive = tmp_path / "media" / "user" / "PROJECT_USB"
    model_drive = tmp_path / "media" / "user" / "MODEL_USB"
    project_drive.mkdir(parents=True)
    model_drive.mkdir(parents=True)
    project = project_drive / "AI-SU_21_10_2026_PROJECT.zip"
    model = model_drive / "AI-SU_21_10_2026_AISU_LOCAL.zip"
    project.touch()
    model.touch()
    installer = project_drive / "install-ai-su.py"
    installer.touch()

    assert discover_archives(installer, [tmp_path / "media" / "user"]) == (project, model)


def test_rejects_archive_when_sha256_sidecar_does_not_match(tmp_path):
    archive = tmp_path / "project.zip"
    archive.write_bytes(b"archive bytes")
    archive.with_name(archive.name + ".sha256").write_text(f"{'0' * 64}  {archive.name}\n")

    with pytest.raises(ValueError, match="SHA256 archive mismatch"):
        verify_sidecar(archive)


def test_installs_both_archives_as_one_bundle_after_verification(tmp_path):
    project = tmp_path / "project.zip"
    model = tmp_path / "model.zip"
    _make_archive(project, "bundle-manifest.json", {
        "deploy-linux.sh": b"#!/bin/sh\n", "project-data.bin": b"project",
    })
    _make_archive(model, "model-manifest.json", {"ai-su-local.docker.tar": b"local-model"})
    _write_sidecar(project)
    _write_sidecar(model)
    target = tmp_path / "opt" / "ai-su"

    installed = install_archives(project, model, target, deploy=False)

    assert installed == target.resolve()
    assert (target / "project-data.bin").read_bytes() == b"project"
    assert (target / "ai-su-local.docker.tar").read_bytes() == b"local-model"
