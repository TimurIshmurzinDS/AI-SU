from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_container_docs_lead_with_one_command_and_cover_recovery():
    deployment = (ROOT / "docs" / "container_deployment.md").read_text(encoding="utf-8")
    recovery = (ROOT / "docs" / "container_upgrade_and_recovery.md").read_text(encoding="utf-8")
    assert "scripts/up.ps1" in deployment and "scripts/up.sh" in deployment
    assert "core" in deployment and "full" in deployment
    assert "/api/ready/full" in deployment
    assert "Windows 10/11" in deployment and "Ubuntu 22.04/24.04" in deployment
    assert "backup" in recovery.casefold()
    assert "--volumes" in recovery
    assert "snapshot" in recovery.casefold()


def test_readme_is_national_and_container_first():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    opening = "\n".join(readme.splitlines()[:80])
    assert "eight water-management basins" in opening
    assert "scripts\\up.ps1" in opening
    assert "./scripts/up.sh" in opening


def test_private_bundle_dry_run_has_source_data_model_env_and_checksums():
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_private_container_bundle.py"), "--dry-run"],
        cwd=ROOT, text=True, capture_output=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["visibility"] == "private"
    assert report["source_archive"]
    assert report["private_env"]["included"] is False
    assert report["dataset"]["separate_hf_asset"] is True
    assert report["model"]["separate_hf_asset"] is True
    assert report["checksums"] == "sha256"
    source = (ROOT / "scripts" / "build_private_container_bundle.py").read_text(encoding="utf-8")
    assert "secret_values" not in source
    assert '".git"' in source


def test_hf_publishers_can_use_existing_huggingface_login_without_printing_token():
    for name in ("publish_hf_model.py", "publish_hf_dataset.py"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "get_token" in source
        assert "private" in source


def test_national_basin_reference_normalizer_contract(tmp_path):
    source = ROOT / "AI-For-Energy-parser" / "tests" / "fixtures" / "kazakhstan_hydrography.geojson"
    output = tmp_path / "basin_boundaries.geojson"
    subprocess.run(
        [
            sys.executable, str(ROOT / "scripts" / "prepare_national_basin_boundaries.py"),
            "--input", str(source), "--output", str(output),
        ],
        cwd=ROOT, text=True, capture_output=True, check=True,
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload["features"]) == 8
    assert payload["metadata"]["coverage"] == "ALL_EIGHT_KAZAKHSTAN_WATER_BASINS"
    assert len(payload["metadata"]["source_checksum"]) == 64
