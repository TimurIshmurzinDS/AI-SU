from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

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
    assert report["open_water_archive"] == {
        "included": False,
        "path": "AI-Su-open-water-archive",
        "mount_read_only": True,
    }
    assert report["model"]["separate_hf_asset"] is True
    assert report["checksums"] == "sha256"
    assert report["portable_launchers"] == ["install-ai-su.py", "start.ps1", "start.sh", "deploy-linux.sh"]
    assert report["verifier"] == "verify.py"
    assert report["container_image"]["reference"] == "ai-su-app:local"
    source = (ROOT / "scripts" / "build_private_container_bundle.py").read_text(encoding="utf-8")
    assert "secret_values" not in source
    assert '".git"' in source
    assert build_private_container_bundle.BUNDLE_FILES[ROOT / "FULL_REVIEW_20_10_2026.MD"] == "FULL_REVIEW_20_10_2026.MD"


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


def test_private_bundle_can_rebuild_app_image_from_current_workspace(monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))

        class Result:
            returncode = 0

        return Result()

    monkeypatch.setattr(build_private_container_bundle.subprocess, "run", fake_run)
    build_private_container_bundle._build_current_app_image(
        "ai-su-app:release", source_revision="abc123", build_id="bundle-20261021",
    )

    assert calls == [(
        [
            "docker", "build", "--target", "ai-su-app",
            "--build-arg", "APP_BUILD_SHA=abc123",
            "--build-arg", "APP_BUILD_ID=bundle-20261021",
            "--tag", "ai-su-app:release", ".",
        ],
        {"cwd": build_private_container_bundle.ROOT, "check": True},
    )]


def test_private_bundle_exports_compose_dependencies_without_app_or_local_model(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, stdout=(
            "ai-su-app:release\npostgres:17-bookworm\npostgres:16-bookworm\n"
            "postgres:17-bookworm\nontotext/graphdb:11.4.3\nai-su-local:local\n"
        ))

    monkeypatch.setattr(build_private_container_bundle.subprocess, "run", fake_run)
    target = tmp_path / "dependencies.tar"
    images = build_private_container_bundle._save_dependency_images(
        target, env_file=tmp_path / ".env", app_reference="ai-su-app:release",
    )

    assert images == ["ontotext/graphdb:11.4.3", "postgres:16-bookworm", "postgres:17-bookworm"]
    assert calls[0][0][-2:] == ["config", "--images"]
    assert calls[1][0] == ["docker", "image", "save", "--output", str(target), *images]


def test_app_image_keeps_versioned_aoi_registry_and_creates_runtime_storage_mountpoint():
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "backend/resources/open-water-aois" not in dockerignore
    assert "COPY backend/ /app/backend/" in dockerfile
    assert "mkdir -p /app/AI-For-Energy-parser/storage" in dockerfile
    assert "ln -s /var/lib/ai-su/parser /app/AI-For-Energy-parser/storage" in dockerfile


def test_private_bundle_launchers_are_offline_and_one_command():
    windows = (ROOT / "scripts" / "bundle_start.ps1").read_text(encoding="utf-8")
    ubuntu = (ROOT / "scripts" / "bundle_start.sh").read_text(encoding="utf-8")
    assert "docker image load" in windows
    assert "-NoBuild" in windows
    assert "AI-Su-dataset" in windows and "deployment_snapshot" in windows
    assert "OPEN_WATER_ARCHIVE_ROOT" in windows
    assert "docker image load" in ubuntu
    assert "--no-build" in ubuntu
    assert "AI-Su-dataset" in ubuntu and "deployment_snapshot" in ubuntu
    assert "OPEN_WATER_ARCHIVE_ROOT" in ubuntu
    assert "-LiveData" in windows
    assert "--live-data" in ubuntu
    assert "--cloudflare" in ubuntu


def test_open_water_archive_is_a_separate_read_only_runtime_mount():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    deployer = (ROOT / "scripts" / "bundle_deploy_linux.sh").read_text(encoding="utf-8")
    assert "${OPEN_WATER_ARCHIVE_ROOT:-./release/empty-open-water-archive}" in compose
    assert "target: /var/lib/ai-su/parser/eo/full_extent" in compose
    assert "read_only: true" in compose
    assert "OPEN_WATER_ARCHIVE_ROOT" in deployer


def _three_scope_archive(source):
    from backend.eo import archive_jobs
    from backend.eo.test_full_extent import plan_for_square
    from backend.eo.test_archive_jobs import Archive, reader
    scopes = ["BALKHASH_LAKE", "ILI_KAZAKHSTAN_RIVER", "ILI_DELTA"]
    paths = []
    for scope in scopes:
        job = archive_jobs.create_job(source, geometry=plan_for_square(120), start="2024-01-01", end="2024-01-31",
                                      provenance={"source": "local raster fixture", "scope": scope},
                                      resolution_m=30, tile_pixels=2)
        archive_jobs.run_job(job, archive=Archive(), reader=reader)
        paths.append(job)
    return paths


def test_private_bundle_rejects_obsolete_radiometry_before_copy(tmp_path):
    from backend.eo import archive_jobs
    source = tmp_path / "obsolete"
    for old in _three_scope_archive(source):
        plan = archive_jobs._load(old / "plan.json")
        plan["grid"]["method_version"] = "open-s2-ndwi-fixed-grid-v1"
        archive_jobs._atomic_json(old / "plan.json", plan)
        for month in plan["months"]:
            monthly_path = old / "months" / month / "result.json"
            monthly = archive_jobs._load(monthly_path)
            monthly["plan_sha256"] = archive_jobs._sha(old / "plan.json")
            archive_jobs._atomic_json(monthly_path, monthly)
        result = archive_jobs._load(old / "result.json")
        result["method_version"] = plan["grid"]["method_version"]
        archive_jobs._atomic_json(old / "result.json", result)
        pointer = archive_jobs._load(old / "publication.json")
        pointer.update(plan_sha256=archive_jobs._sha(old / "plan.json"),
                       result_sha256=archive_jobs._sha(old / "result.json"))
        archive_jobs._atomic_json(old / "publication.json", pointer)
        assert archive_jobs.load_published_result(old, verify_masks=True)["state"] == "COMPLETE"
    target = tmp_path / "bundle-archive"
    with pytest.raises(RuntimeError, match="obsolete method"):
        build_private_container_bundle._copy_verified_open_water_archive(source, target)
    assert not target.exists()


def test_private_bundle_copies_only_a_verified_three_scope_open_water_archive(tmp_path):
    source = tmp_path / "full_extent"
    jobs = _three_scope_archive(source)
    target = tmp_path / "bundle" / "AI-Su-open-water-archive"
    report = build_private_container_bundle._copy_verified_open_water_archive(source, target)

    assert report["included"] is True
    assert report["job_count"] == 3
    assert report["scopes"] == ["BALKHASH_LAKE", "ILI_DELTA", "ILI_KAZAKHSTAN_RIVER"]
    audit = json.loads((target / "numerical-audit.json").read_text())
    assert audit["verification_state"] == "PASS"
    assert audit["temporal_state"] == "COMPLETE"
    assert audit["checked_months"] == 3
    assert report["numerical_audit"]["sha256"] == build_private_container_bundle.sha256(target / "numerical-audit.json")

    shutil.rmtree(jobs[2])
    with pytest.raises(RuntimeError, match="ILI_DELTA"):
        build_private_container_bundle._copy_verified_open_water_archive(source, tmp_path / "bad-target")


def test_private_bundle_rejects_numerically_wrong_archive_with_valid_checksums(tmp_path):
    from backend.eo import archive_jobs
    source = tmp_path / "full_extent"
    jobs = _three_scope_archive(source)
    document = archive_jobs._load(jobs[0] / "result.json")
    document["monthly"][0]["water_area_lower_km2"] += 1
    document["monthly"][0]["water_area_km2"] += 1
    archive_jobs._atomic_json(jobs[0] / "result.json", document)
    archive_jobs._publish_verified_result(jobs[0])
    with pytest.raises(RuntimeError, match="numerical audit"):
        build_private_container_bundle._copy_verified_open_water_archive(source, tmp_path / "bundle-archive")


def test_private_bundle_adds_only_source_objects_referenced_by_validated_geometry(tmp_path):
    import hashlib

    source_root = tmp_path / "source"
    snapshot = tmp_path / "snapshot"
    bronze = snapshot / "runtime/AI-For-Energy-parser/storage/bronze"
    (bronze / "spatial_representations").mkdir(parents=True)
    (bronze / "manifests").mkdir()
    payload = b"required geometry source"
    checksum = hashlib.sha256(payload).hexdigest()
    source = source_root / "AI-For-Energy-parser/storage/bronze/objects" / checksum[:2] / checksum / "original.json"
    source.parent.mkdir(parents=True)
    source.write_bytes(payload)
    (bronze / "spatial_representations/spatial-one.json").write_text(json.dumps({
        "validation_status": "VALIDATED", "source_asset_id": "asset-one",
    }))
    (bronze / "manifests/asset-one.json").write_text(json.dumps({
        "asset_id": "asset-one", "sha256": checksum, "stored_path": r"C:\old\original.json",
    }))
    (snapshot / "ai-energy-deployment-snapshot.json").write_text(json.dumps({"files": {}}))

    copied = build_private_container_bundle._include_spatial_source_objects(snapshot, source_root=source_root)

    assert copied == 1
    target = bronze / "objects" / checksum[:2] / checksum / "original.json"
    assert target.read_bytes() == payload
    manifest = json.loads((snapshot / "ai-energy-deployment-snapshot.json").read_text())
    assert manifest["files"][target.relative_to(snapshot).as_posix()]["sha256"] == checksum
    source.write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="checksum"):
        build_private_container_bundle._include_spatial_source_objects(snapshot, source_root=source_root)


def test_bundle_launcher_reloads_pinned_image_even_if_local_tag_exists(tmp_path):
    git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git" / "bin" / "bash.exe"
    if not git_bash.is_file():
        pytest.skip("Git Bash is required for the Windows launcher behavior test")

    def git_path(path: Path) -> str:
        result = subprocess.run(
            [str(git_bash), "-lc", f"cygpath -u '{path.as_posix()}'"],
            text=True, capture_output=True, check=True,
        )
        return result.stdout.strip()

    bundle = tmp_path / "bundle"
    fake_bin = tmp_path / "bin"
    project = bundle / "runtime" / "AI-For-Energy"
    snapshot = bundle / "AI-Su-dataset" / "deployment_snapshot"
    fake_bin.mkdir(parents=True)
    (project / "scripts").mkdir(parents=True)
    snapshot.mkdir(parents=True)
    shutil.copy2(ROOT / "scripts" / "bundle_start.sh", bundle / "start.sh")
    (bundle / ".env").write_text("AI_SU_PUBLIC_DOMAIN=aisu.space\n", encoding="utf-8")
    (bundle / "ai-su-app.docker.tar").write_bytes(b"pinned-image")
    (snapshot / "ai-energy-deployment-snapshot.json").write_text("{}\n", encoding="utf-8")
    (project / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    call_log = bundle / "docker-calls.log"
    (fake_bin / "docker").write_text(
        "#!/usr/bin/env bash\n"
        "printf '%s\\n' \"$*\" >> \"$BUNDLE_TEST_LOG\"\n"
        "exit 0\n",
        encoding="utf-8",
    )
    (project / "scripts" / "up.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")

    command = (
        f"chmod +x '{git_path(fake_bin / 'docker')}' "
        f"'{git_path(project / 'scripts' / 'up.sh')}'; "
        f"export PATH='{git_path(fake_bin)}':$PATH; "
        f"export BUNDLE_TEST_LOG='{git_path(call_log)}'; "
        f"'{git_path(bundle / 'start.sh')}' --dry-run"
    )
    result = subprocess.run(
        [str(git_bash), "-lc", command], text=True, capture_output=True, check=False,
    )

    assert result.returncode == 0, result.stderr
    assert "image load --input" in call_log.read_text(encoding="utf-8")


def test_linux_deployer_supports_ubuntu_25_10_and_non_root_docker_users():
    if sys.platform == "win32":
        pytest.skip("Linux launcher execution is verified inside the release container")
    deployer = ROOT / "scripts" / "bundle_deploy_linux.sh"
    result = subprocess.run(
        ["bash", str(deployer), "--help"],
        cwd=ROOT, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0
    assert "Ubuntu 22.04/24.04/25.10" in result.stdout
    assert "--profile full" in result.stdout
    assert "live-data" in result.stdout
    assert "cloudflare" in result.stdout
    deployer_text = deployer.read_text(encoding="utf-8")
    assert '"25.10"' in deployer_text
    assert 'docker info >/dev/null 2>&1' in deployer_text
    assert 'if [[ "${EUID:-$(id -u)}" -eq 0 ]]' in deployer_text
    assert 'env_value FRONTEND_URL' in deployer_text


def test_linux_deployer_has_current_os_and_privilege_guidance():
    deployer = (ROOT / "scripts" / "bundle_deploy_linux.sh").read_text(encoding="utf-8")
    assert "Ubuntu 22.04/24.04/25.10" in deployer
    assert "Docker and Compose must already be installed and accessible" in deployer
    assert 'systemctl enable --now docker' in deployer


def test_root_linux_deployer_provisions_private_initial_admin_credentials():
    deployer = (ROOT / "scripts" / "bundle_deploy_linux.sh").read_text(
        encoding="utf-8"
    )
    assert "initial-admin-credentials.txt" in deployer
    assert "AI_ENERGY_INITIAL_ADMIN_PASSWORD" in deployer
    assert "scripts/create_admin.py" in deployer
    assert "chmod 600" in deployer
    assert "printf 'email=%s\\npassword=%s\\n'" in deployer
    assert "echo \"$admin_password\"" not in deployer


def test_root_linux_deployer_refuses_bundle_without_verifier(tmp_path):
    git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git" / "bin" / "bash.exe"
    if not git_bash.is_file():
        pytest.skip("Git Bash is required for the Windows launcher contract test")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    deployer = bundle / "deploy-linux.sh"
    shutil.copy2(ROOT / "scripts" / "bundle_deploy_linux.sh", deployer)
    (bundle / "start.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (bundle / ".env").write_text("AI_SU_PUBLIC_DOMAIN=aisu.space\n", encoding="utf-8")

    result = subprocess.run(
        [str(git_bash), str(deployer)], text=True, capture_output=True, check=False,
    )

    assert result.returncode == 1
    assert "verify.py is missing" in result.stderr


def test_root_linux_deployer_refuses_bundle_without_manifest(tmp_path):
    git_bash = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git" / "bin" / "bash.exe"
    if not git_bash.is_file():
        pytest.skip("Git Bash is required for the Windows launcher contract test")
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    deployer = bundle / "deploy-linux.sh"
    shutil.copy2(ROOT / "scripts" / "bundle_deploy_linux.sh", deployer)
    (bundle / "verify.py").write_text("raise SystemExit(0)\n", encoding="utf-8")
    (bundle / "start.sh").write_text("#!/usr/bin/env bash\nexit 0\n", encoding="utf-8")
    (bundle / ".env").write_text("AI_SU_PUBLIC_DOMAIN=aisu.space\n", encoding="utf-8")

    result = subprocess.run(
        [str(git_bash), str(deployer)], text=True, capture_output=True, check=False,
    )

    assert result.returncode == 1
    assert "bundle-manifest.json is missing" in result.stderr


def test_dry_run_does_not_depend_on_host_port_availability():
    windows = (ROOT / "scripts" / "up.ps1").read_text(encoding="utf-8")
    ubuntu = (ROOT / "scripts" / "up.sh").read_text(encoding="utf-8")
    assert "IsNullOrWhiteSpace($runningApp) -and -not $DryRun" in windows
    assert '(( dry_run == 0 )) && [[ -z "$running_app" ]]' in ubuntu


def test_source_archive_keeps_storage_code_but_excludes_runtime_data(tmp_path, monkeypatch):
    source_root = tmp_path / "project"
    storage_code = source_root / "AI-For-Energy-parser" / "src" / "storage" / "catalog.py"
    parser_runtime = source_root / "AI-For-Energy-parser" / "storage" / "raw.bin"
    model_cache = source_root / "research" / "model-cache" / "weights.safetensors"
    checkpoint = source_root / "research" / "checkpoints" / "adapter.bin"
    compose_override = source_root / "compose.local.yml"
    for path in (storage_code, parser_runtime, model_cache, checkpoint, compose_override):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")
    monkeypatch.setattr(build_private_container_bundle, "ROOT", source_root)

    archive = tmp_path / "source.zip"
    build_private_container_bundle._source_archive(archive)
    with zipfile.ZipFile(archive) as source_zip:
        names = set(source_zip.namelist())
    assert "AI-For-Energy/AI-For-Energy-parser/src/storage/catalog.py" in names
    assert "AI-For-Energy/compose.local.yml" in names
    assert not any(name.startswith("AI-For-Energy/AI-For-Energy-parser/storage/") for name in names)
    assert not any(name.startswith("AI-For-Energy/research/model-cache/") for name in names)
    assert not any(name.startswith("AI-For-Energy/research/checkpoints/") for name in names)


def test_hf_publishers_can_use_existing_huggingface_login_without_printing_token():
    for name in ("publish_hf_model.py", "publish_hf_dataset.py"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "get_token" in source
        assert "private" in source


def test_local_model_package_includes_offline_base_and_adapter(tmp_path):
    adapter = tmp_path / "adapter"
    base = tmp_path / "base"
    adapter.mkdir()
    base.mkdir()
    (adapter / "adapter_config.json").write_text("{}")
    (adapter / "adapter_model.safetensors").write_bytes(b"adapter")
    (base / "config.json").write_text("{}")
    (base / "model.safetensors").write_bytes(b"base")
    target = tmp_path / "package"
    build_private_container_bundle._copy_model_package(adapter, base, target)
    assert (target / "adapter_model.safetensors").read_bytes() == b"adapter"
    assert (target / "base" / "model.safetensors").read_bytes() == b"base"


def test_linux_launcher_accepts_local_ai_profile():
    launcher = (ROOT / "scripts" / "up.sh").read_text(encoding="utf-8")
    assert "--local-ai)" in launcher
    assert "compose_args+=(--profile local-ai)" in launcher
    assert "http://aisu-local:8010" in launcher


def test_linux_bundle_loads_dependency_images_and_can_disable_gpu(tmp_path):
    bash = shutil.which("bash")
    if sys.platform == "win32":
        bash = str(Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Git/bin/bash.exe")
    if not bash or not Path(bash).is_file():
        pytest.skip("Bash required")
    bundle = tmp_path / "bundle"
    project = bundle / "runtime/AI-For-Energy"
    (project / "scripts").mkdir(parents=True)
    fake_bin = bundle / "bin"
    fake_bin.mkdir()
    snapshot = bundle / "AI-Su-dataset/deployment_snapshot"
    snapshot.mkdir(parents=True)
    (snapshot / "ai-energy-deployment-snapshot.json").write_text("{}")
    for name in (".env", "ai-su-app.docker.tar", "ai-su-dependencies.docker.tar", "ai-su-local.docker.tar"):
        (bundle / name).write_text("")
    (project / "docker-compose.yml").write_text("services: {}")
    (fake_bin / "docker").write_text('#!/usr/bin/env bash\necho "DOCKER:$*"\n')
    (project / "scripts/up.sh").write_text('#!/usr/bin/env bash\necho "UP:$* LOCAL_ENABLED:$AI_SU_LOCAL_ENABLED"\n')
    shutil.copy2(ROOT / "scripts/bundle_start.sh", bundle / "start.sh")
    def posix(path):
        if sys.platform != "win32":
            return str(path)
        return subprocess.check_output([bash, "-c", 'cygpath -u "$1"', "bash", str(path)], text=True).strip()
    command = 'chmod +x "$1/bin/docker" "$1/runtime/AI-For-Energy/scripts/up.sh"; export PATH="$1/bin:$PATH"; bash "$1/start.sh" --no-local-ai --dry-run'
    result = subprocess.run([bash, "-c", command, "bash", posix(bundle)], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    assert "ai-su-dependencies.docker.tar" in result.stdout
    assert "LOCAL_ENABLED:false" in result.stdout
    assert "ai-su-local.docker.tar" not in result.stdout
    assert "--no-build" in result.stdout


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell launcher")
def test_windows_bundle_loads_dependency_archive_before_compose(tmp_path):
    bundle = tmp_path / "bundle"
    project = bundle / "runtime" / "AI-For-Energy"
    (project / "scripts").mkdir(parents=True)
    snapshot = bundle / "AI-Su-dataset" / "deployment_snapshot"
    snapshot.mkdir(parents=True)
    for name in (".env", "ai-su-app.docker.tar", "ai-su-dependencies.docker.tar"):
        (bundle / name).write_text("")
    (snapshot / "ai-energy-deployment-snapshot.json").write_text("{}")
    (project / "docker-compose.yml").write_text("services: {}")
    (project / "scripts/up.ps1").write_text("$global:LASTEXITCODE = 0\n")
    shutil.copy2(ROOT / "scripts/bundle_start.ps1", bundle / "start.ps1")
    wrapper = tmp_path / "launch.ps1"
    wrapper.write_text(
        "function global:docker {\n"
        "  param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Arguments)\n"
        "  $Arguments -join ' ' | Add-Content -LiteralPath $env:BUNDLE_TEST_LOG\n"
        "  $global:LASTEXITCODE = 0\n"
        "}\n"
        "& (Join-Path $PSScriptRoot 'bundle/start.ps1') -DryRun\n"
    )
    log = tmp_path / "docker.log"
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(wrapper)],
        env={**os.environ, "BUNDLE_TEST_LOG": str(log)}, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    loads = [line for line in log.read_text().splitlines() if "image load" in line]
    assert len(loads) == 2
    assert "ai-su-app.docker.tar" in loads[0]
    assert "ai-su-dependencies.docker.tar" in loads[1]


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
