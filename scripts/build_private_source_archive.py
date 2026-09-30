"""Build a private, deterministic parser source/evidence archive for team hand-off."""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
STORAGE = ROOT / "AI-For-Energy-parser" / "storage"
OUT = ROOT / "release" / "staging" / "hf-dataset" / "source_archive"
HF_MANIFEST = OUT.parent / "manifest.json"
LICENSING = OUT.parent / "source_licensing.json"

ARCHIVES = {
    "source_assets.tar": (
        "bronze", "raw", "imports", "web_assets", "discovery", "crawl",
    ),
    "evidence_products.tar": (
        "evidence", "extracted", "candidates", "validated", "canonical",
        "profiles", "graph", "hydrology", "orchestration", "web_pipeline",
        "web_refresh", "web_relations", "web_semantics", "backfill", "backups",
    ),
}
TEXT_SUFFIXES = {
    ".json", ".jsonl", ".yaml", ".yml", ".toml", ".txt", ".md", ".csv",
    ".tsv", ".xml", ".html", ".htm", ".ttl", ".nq", ".nt", ".py",
}
SECRET_PATTERNS = {
    "anthropic_token": re.compile(rb"sk-ant-[A-Za-z0-9_-]{12,}"),
    "huggingface_token": re.compile(rb"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{20,}"),
    "github_token": re.compile(rb"(?:ghp_|github_pat_)[A-Za-z0-9_]{20,}"),
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def selected_files(directories: tuple[str, ...]) -> list[Path]:
    files: list[Path] = []
    for name in directories:
        directory = STORAGE / name
        if not directory.is_dir():
            raise RuntimeError(f"Required storage layer is missing: {directory}")
        files.extend(path for path in directory.rglob("*") if path.is_file())
    return sorted(files, key=lambda path: path.relative_to(STORAGE).as_posix())


def scan_secrets(files: list[Path]) -> None:
    findings: list[tuple[str, str]] = []
    for path in files:
        if path.name.lower() in {".env", "credentials.json", "secrets.json"}:
            findings.append((path.relative_to(STORAGE).as_posix(), "credential_filename"))
            continue
        if path.suffix.lower() not in TEXT_SUFFIXES or path.stat().st_size > 20 * 1024 * 1024:
            continue
        data = path.read_bytes()
        for label, pattern in SECRET_PATTERNS.items():
            if pattern.search(data):
                findings.append((path.relative_to(STORAGE).as_posix(), label))
    if findings:
        detail = ", ".join(f"{label}:{name}" for name, label in findings[:20])
        raise RuntimeError(f"Source archive secret scan failed: {detail}")


def normalized(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = 0
    info.gid = 0
    info.uname = ""
    info.gname = ""
    info.mtime = 0
    info.mode = 0o644
    return info


def build_archive(name: str, directories: tuple[str, ...]) -> dict[str, object]:
    files = selected_files(directories)
    scan_secrets(files)
    destination = OUT / name
    with tarfile.open(destination, "w", format=tarfile.PAX_FORMAT) as archive:
        for path in files:
            relative = path.relative_to(STORAGE).as_posix()
            archive.add(path, arcname=f"storage/{relative}", recursive=False, filter=normalized)
    return {
        "path": name,
        "sha256": sha256(destination),
        "bytes": destination.stat().st_size,
        "files": len(files),
        "source_bytes": sum(path.stat().st_size for path in files),
        "layers": list(directories),
    }


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.tar"):
        old.unlink()
    archives = [build_archive(name, directories) for name, directories in ARCHIVES.items()]
    manifest = {
        "schema": "ai-energy-private-source-archive/v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "visibility": "PRIVATE_COLLABORATOR_HANDOFF",
        "purpose": "Reparse/provenance reproduction; not required for application startup",
        "storage_root": "AI-For-Energy-parser/storage",
        "archives": archives,
        "totals": {
            "files": sum(int(item["files"]) for item in archives),
            "source_bytes": sum(int(item["source_bytes"]) for item in archives),
            "archive_bytes": sum(int(item["bytes"]) for item in archives),
        },
        "excluded_ephemeral_layers": ["temp", "quarantine", "silver"],
        "secret_scan": "PASS",
        "public_redistribution_allowed": False,
    }
    (OUT / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    hf_manifest = json.loads(HF_MANIFEST.read_text(encoding="utf-8"))
    hf_manifest["safety"]["raw_assets_included"] = True
    hf_manifest["safety"]["raw_assets_visibility"] = "private_only"
    hf_manifest["private_source_archive"] = {
        "path": "source_archive/manifest.json",
        "files": manifest["totals"]["files"],
        "source_bytes": manifest["totals"]["source_bytes"],
        "secret_scan": "PASS",
    }
    HF_MANIFEST.write_text(
        json.dumps(hf_manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    licensing = json.loads(LICENSING.read_text(encoding="utf-8"))
    licensing["private_source_archive_included"] = True
    licensing["public_release_allowed"] = False
    licensing["private_handoff_notice"] = (
        "Raw/source assets are restricted to authorized project collaborators; "
        "source-specific terms still apply and public redistribution remains blocked."
    )
    LICENSING.write_text(
        json.dumps(licensing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(manifest["totals"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
