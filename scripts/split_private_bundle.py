"""Package the platform and its optional offline local model as two ZIPs."""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT_ZIP = "AI-SU_21_10_2026_PROJECT.zip"
MODEL_ZIP = "AI-SU_21_10_2026_AISU_LOCAL.zip"
MAX_ARCHIVE_BYTES = 24_000_000_000


def partition_files(files: dict) -> tuple[dict, dict]:
    project, model = {}, {}
    for name, entry in files.items():
        target = model if name == "ai-su-local.docker.tar" or name.startswith("AI-Su-model-8b-v0.3.0/") else project
        target[name] = entry
    return project, model


def _metadata(data: bytes) -> dict:
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def build(bundle: Path, output: Path) -> list[Path]:
    original = json.loads((bundle / "bundle-manifest.json").read_text(encoding="utf-8"))
    project, model = partition_files(original["files"])
    required = {"ai-su-local.docker.tar", "AI-Su-model-8b-v0.3.0/base/config.json", "AI-Su-model-8b-v0.3.0/adapter_model.safetensors"}
    if not required.issubset(model):
        raise ValueError("The input bundle has no complete offline model package")
    archives = [output / PROJECT_ZIP, output / MODEL_ZIP]
    installer_copy = output / "install-ai-su.py"
    sidecars = [Path(str(path) + ".sha256") for path in archives]
    if any(path.exists() for path in [*archives, *sidecars, installer_copy]):
        raise FileExistsError("Refusing to overwrite an existing split ZIP")
    output.mkdir(parents=True, exist_ok=True)
    replacements = {
        "start.sh": ROOT / "scripts/bundle_start.sh",
        "start.ps1": ROOT / "scripts/bundle_start.ps1",
        "install-ai-su.py": ROOT / "scripts/install_private_zips.py",
        "verify.py": ROOT / "scripts/verify_private_bundle.py",
        "INSTALL_LINUX_RU.md": ROOT / "docs/INSTALL_LINUX_RU.md",
        "README.md": ROOT / "docs/INSTALL_LINUX_RU.md",
    }
    overrides = {name: path.read_bytes() for name, path in replacements.items()}
    prefix = bundle.name + "/"
    (ROOT / ".test-tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="split-bundle-", dir=ROOT / ".test-tmp") as temp:
        source_zip = Path(temp) / "source.zip"
        source_updates = {
            "scripts/bundle_start.sh", "scripts/bundle_start.ps1", "scripts/verify_private_bundle.py", "scripts/split_private_bundle.py",
            "scripts/build_private_container_bundle.py",
            "scripts/install_private_zips.py", "tests/test_split_private_bundle.py",
            "tests/test_install_private_zips.py", "tests/test_portable_release.py",
            "docs/INSTALL_LINUX_RU.md",
            "frontend/src/pages/Map.tsx", "frontend/src/pages/Map.css",
            "frontend/e2e/map-workbench.spec.ts",
        }
        with zipfile.ZipFile(bundle / "AI-For-Energy-source.zip") as src, zipfile.ZipFile(source_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as dst:
            for info in src.infolist():
                relative = info.filename.removeprefix("AI-For-Energy/")
                if relative not in source_updates:
                    dst.writestr(info, src.read(info))
            for relative in sorted(source_updates):
                dst.write(ROOT / relative, "AI-For-Energy/" + relative)
        source_bytes = source_zip.read_bytes()
        overrides["AI-For-Energy-source.zip"] = source_bytes
        for name, data in overrides.items():
            project[name] = _metadata(data)
        # Ship a tiny executable helper beside the two large archives as well
        # as inside the project ZIP, so users can launch the verified installer
        # without first extracting either archive by hand.
        created_paths: list[Path] = []
        core_manifest = {
            **original, "files": project,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "model": {"included": False, "separate_archive": MODEL_ZIP},
            "local_model_image": {"included": False, "separate_archive": MODEL_ZIP},
        }
        model_readme = overrides["INSTALL_LINUX_RU.md"]
        model["README_AISU_LOCAL.md"] = _metadata(model_readme)
        model_manifest = {"schema": "ai-su-local-addon/v1", "files": model, "requires_project_archive": PROJECT_ZIP}
        try:
            with installer_copy.open("xb") as installer_stream:
                created_paths.append(installer_copy)
                installer_stream.write(overrides["install-ai-su.py"])
            for path, entries, manifest_name, manifest in (
                (archives[0], project, "bundle-manifest.json", core_manifest),
                (archives[1], model, "model-manifest.json", model_manifest),
            ):
                print(f"Writing {path.name} ({sum(x['bytes'] for x in entries.values()) / 1e9:.2f} GB)", flush=True)
                with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED, allowZip64=True) as archive:
                    created_paths.append(path)
                    for name in sorted(entries):
                        if name in overrides:
                            archive.writestr(prefix + name, overrides[name])
                        elif name == "README_AISU_LOCAL.md":
                            archive.writestr(prefix + name, model_readme)
                        else:
                            archive.write(bundle / name, prefix + name)
                    archive.writestr(prefix + manifest_name, _json(manifest))
                archive_size = path.stat().st_size
                if archive_size > MAX_ARCHIVE_BYTES:
                    raise ValueError(
                        f"{path.name} is {archive_size} bytes; each USB ZIP must be at most "
                        f"{MAX_ARCHIVE_BYTES} bytes (24 GB decimal)"
                    )
                checksum = _file_sha256(path)
                sidecar = Path(str(path) + ".sha256")
                with sidecar.open("x", encoding="ascii") as sidecar_stream:
                    created_paths.append(sidecar)
                    sidecar_stream.write(f"{checksum}  {path.name}\n")
                print(f"Created {path.name}: {archive_size} bytes (SHA-256 sidecar written)", flush=True)
        except BaseException:
            for path in created_paths:
                path.unlink(missing_ok=True)
            raise
    return archives


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.bundle.resolve(), args.output.resolve())
