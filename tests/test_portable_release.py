from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

from scripts import build_private_container_bundle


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
    assert report["portable_launchers"] == ["start.ps1", "start.sh"]
    assert report["verifier"] == "verify.py"
    assert report["container_image"]["reference"] == "ai-su-app:local"
    source = (ROOT / "scripts" / "build_private_container_bundle.py").read_text(encoding="utf-8")
    assert "secret_values" not in source
    assert '".git"' in source


def test_private_bundle_normalizes_custom_image_to_portable_local_tag(monkeypatch, tmp_path):
    calls = []

    class Result:
        returncode = 0

    def fake_run(command, **_kwargs):
        calls.append(command)
        return Result()

    monkeypatch.setattr(build_private_container_bundle.subprocess, "run", fake_run)
    build_private_container_bundle._save_image_archive(
        "ai-su-app:revision", tmp_path / "image.tar",
    )
    assert calls == [
        ["docker", "image", "tag", "ai-su-app:revision", "ai-su-app:local"],
        ["docker", "image", "save", "--output", str(tmp_path / "image.tar"), "ai-su-app:local"],
    ]


def test_private_bundle_launchers_are_offline_and_one_command():
    windows = (ROOT / "scripts" / "bundle_start.ps1").read_text(encoding="utf-8")
    ubuntu = (ROOT / "scripts" / "bundle_start.sh").read_text(encoding="utf-8")
    assert "docker image load" in windows
    assert "-NoBuild" in windows
    assert "AI-Su-dataset" in windows and "deployment_snapshot" in windows
    assert "docker image load" in ubuntu
    assert "--no-build" in ubuntu
    assert "AI-Su-dataset" in ubuntu and "deployment_snapshot" in ubuntu
    assert "-LiveData" in windows
    assert "--live-data" in ubuntu
    assert "--cloudflare" in ubuntu


def test_dry_run_does_not_depend_on_host_port_availability():
    windows = (ROOT / "scripts" / "up.ps1").read_text(encoding="utf-8")
    ubuntu = (ROOT / "scripts" / "up.sh").read_text(encoding="utf-8")
    assert "IsNullOrWhiteSpace($runningApp) -and -not $DryRun" in windows
    assert '(( dry_run == 0 )) && [[ -z "$running_app" ]]' in ubuntu


def test_source_archive_keeps_storage_code_but_excludes_runtime_data(tmp_path):
    archive = tmp_path / "source.zip"
    build_private_container_bundle._source_archive(archive)
    with zipfile.ZipFile(archive) as source_zip:
        names = set(source_zip.namelist())
    assert "AI-For-Energy/AI-For-Energy-parser/src/storage/catalog.py" in names
    assert not any(name.startswith("AI-For-Energy/AI-For-Energy-parser/storage/") for name in names)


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
