"""Fail-fast validation for a GitHub/Hugging Face deployment hand-off."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values


ROOT = Path(__file__).resolve().parents[1]
REQUIRED_FILES = (
    ".env.example",
    ".env.container.example",
    "Dockerfile",
    "README.md",
    "docker-compose.yml",
    "requirements-all.txt",
    "requirements-local-model.txt",
    "scripts/bootstrap_windows.ps1",
    "scripts/bootstrap_ubuntu.sh",
    "scripts/install_windows.ps1",
    "scripts/install_ubuntu.sh",
    "scripts/up.ps1",
    "scripts/up.sh",
    "scripts/down.ps1",
    "scripts/down.sh",
    "scripts/build_private_container_bundle.py",
    "scripts/start_ai_su_local.ps1",
    "scripts/start_ai_su_local.sh",
    "scripts/smoke_ai_su_local.py",
    "scripts/smoke_forecast_sources.py",
    "scripts/smoke_container_release.ps1",
    "scripts/smoke_container_release.sh",
    "scripts/evaluate_water_analyst.py",
    "scripts/publish_hf_model.py",
    "scripts/start_platform_windows.ps1",
    "scripts/start_platform_ubuntu.sh",
    "scripts/restore_deployment_snapshot.ps1",
    "scripts/restore_deployment_snapshot.sh",
    "backend/api.py",
    "backend/ai_su_local_api.py",
    "backend/weather/routes.py",
    "docs/forecast_sources.md",
    "docs/container_deployment.md",
    "docs/container_upgrade_and_recovery.md",
    "research/benchmarks/water_analyst_v1.jsonl",
    "frontend/package.json",
    "tests/smoke/test_container_release.py",
)
REQUIRED_ENV_KEYS = (
    "APP_ENV",
    "JWT_SECRET_KEY",
    "CREDENTIAL_ENCRYPTION_KEY",
    "APP_DB_PASSWORD",
    "DWH_DB_PASSWORD",
    "ANTHROPIC_API_KEY",
    "CLAUDE_MODEL",
    "AI_SU_LOCAL_ENABLED",
    "AI_SU_LOCAL_URL",
    "AI_SU_LOCAL_MODEL",
    "HF_TOKEN",
)
FORBIDDEN_TRACKED_NAMES = {".env", "graphdb.license"}
FORBIDDEN_TRACKED_SUFFIXES = {
    ".7z", ".bin", ".dump", ".license", ".pt", ".pth", ".rar",
    ".safetensors", ".sql.gz", ".zip",
}

NATIONAL_BASIN_IDS = {
    "ARAL_SYRDARYA", "BALKHASH_ALAKOL", "IRTYSH", "ISHIM",
    "NURA_SARYSU", "TOBOL_TORGAI", "ZHAYIK_CASPIAN", "SHU_TALAS",
}


def operational_contract_failures(root: Path = ROOT) -> list[str]:
    """Static fail-fast gates for the national operational map contract."""
    failures: list[str] = []

    basin_source = (root / "frontend/src/features/map/basinVisuals.ts").read_text(encoding="utf-8")
    missing_basins = sorted(basin for basin in NATIONAL_BASIN_IDS if f'"{basin}"' not in basin_source)
    if missing_basins:
        failures.append(f"national basin catalogue is incomplete: {', '.join(missing_basins)}")

    forecast_source = (root / "AI-For-Energy-parser/src/orchestration/forecast_sync.py").read_text(encoding="utf-8")
    for marker, label in (
        ('SUPPORTED_MODELS = ("gfs", "aifs")', "GFS+AIFS scheduler"),
        ('"gfs": (384,', "GFS extended horizon"),
        ('"aifs": (360,', "AIFS extended horizon"),
    ):
        if marker not in forecast_source:
            failures.append(f"missing operational forecast gate: {label}")

    source_plan = (root / "AI-For-Energy-parser/src/orchestration/all_sources.py").read_text(encoding="utf-8")
    for source_id in (
        "kazhydromet-water", "data-egov-water", "kz-renewable-registry-hydro",
        "hydrolakes-kazakhstan", "openstreetmap-kazakhstan-hydro", "copernicus-kazakhstan",
    ):
        if f'"{source_id}"' not in source_plan:
            failures.append(f"national water source is missing from orchestration: {source_id}")
    registry_source = (root / "AI-For-Energy-parser/src/importers/kz_hydro_registry.py").read_text(encoding="utf-8")
    if "is_kazakhstan_hydropower_row" not in registry_source or "across all Kazakhstan regions" not in registry_source:
        failures.append("hydropower registry is not pinned to all-Kazakhstan scope")

    map_source = (root / "frontend/src/pages/Map.tsx").read_text(encoding="utf-8")
    symbol_source = (root / "frontend/src/features/map/semanticSymbols.ts").read_text(encoding="utf-8")
    if "semanticSymbolHtml" not in map_source or "L.divIcon" not in map_source:
        failures.append("main map does not render semantic operational symbols")
    if '"dam"' not in symbol_source or '"gauge"' not in symbol_source or '"waterbody"' not in symbol_source:
        failures.append("semantic map symbol catalogue is incomplete")
    if "L.circleMarker([feature.lat, feature.lon]" in map_source:
        failures.append("main map regressed to generic point scatter")

    app_source = (root / "frontend/src/App.tsx").read_text(encoding="utf-8")
    theme_source = (root / "frontend/src/features/weather/themes.ts").read_text(encoding="utf-8")
    if 'path="/weather"' not in app_source:
        failures.append("separate weather forecast workspace route is missing")
    for theme_id in ("weather", "soil", "fire", "snow_ice", "hydrometeorology"):
        if f'id: "{theme_id}"' not in theme_source:
            failures.append(f"weather theme is missing: {theme_id}")

    eo_source = (root / "backend/eo/products.py").read_text(encoding="utf-8")
    for marker in (
        "SATELLITE_ACTIVE_FIRE", "ACTIVE_FIRE_ARTIFACT_NOT_PUBLISHED",
        "layer_availability", "active_fire_observations",
    ):
        if marker not in eo_source:
            failures.append(f"satellite availability contract is missing: {marker}")
    return failures


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=ROOT, text=True, capture_output=True, check=True
    )
    return result.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--require-clean", action="store_true",
        help="also fail when tracked or untracked Git changes exist",
    )
    args = parser.parse_args()
    failures: list[str] = []
    operational_failures = operational_contract_failures(ROOT)
    failures.extend(operational_failures)

    missing_files = [item for item in REQUIRED_FILES if not (ROOT / item).is_file()]
    failures.extend(f"missing required file: {item}" for item in missing_files)

    template = dotenv_values(ROOT / ".env.example")
    missing_env = [key for key in REQUIRED_ENV_KEYS if key not in template]
    failures.extend(f"missing .env.example key: {key}" for key in missing_env)

    container_template = dotenv_values(ROOT / ".env.container.example")
    container_required = {
        "APP_DB_PASSWORD", "DWH_DB_PASSWORD", "JWT_SECRET_KEY",
        "CREDENTIAL_ENCRYPTION_KEY", "SNAPSHOT_ROOT",
    }
    for key in sorted(container_required - set(container_template)):
        failures.append(f"missing .env.container.example key: {key}")

    tracked = git("ls-files").splitlines()
    forbidden: list[str] = []
    for item in tracked:
        path = Path(item)
        lower = item.casefold()
        if path.name.casefold() in FORBIDDEN_TRACKED_NAMES:
            forbidden.append(item)
            continue
        if lower.startswith("release/staging/"):
            forbidden.append(item)
            continue
        if any(lower.endswith(suffix) for suffix in FORBIDDEN_TRACKED_SUFFIXES):
            forbidden.append(item)
    failures.extend(f"forbidden tracked release artifact: {item}" for item in forbidden)

    ignored = subprocess.run(
        ["git", "check-ignore", "-q", ".env"], cwd=ROOT
    ).returncode == 0
    if not ignored:
        failures.append(".env is not ignored by Git")

    if args.require_clean:
        dirty = git("status", "--porcelain")
        if dirty:
            failures.append("Git worktree is not clean")

    source = (ROOT / "backend" / "ai_su_local_api.py").read_text(encoding="utf-8")
    if 'CONTRACT_VERSION = "v0.3.0"' not in source:
        failures.append("AI-Su contract pin is not v0.3.0")
    if "MODEL_REVISION = " not in source or "BASE_REVISION = " not in source:
        failures.append("AI-Su model/base immutable revisions are missing")

    benchmark_process = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "evaluate_water_analyst.py"), "--mode", "tools-only"],
        cwd=ROOT, text=True, capture_output=True,
    )
    try:
        water_benchmark = json.loads(benchmark_process.stdout)
    except json.JSONDecodeError:
        water_benchmark = {"status": "FAIL", "error": benchmark_process.stderr.strip() or "invalid output"}
    if benchmark_process.returncode or water_benchmark.get("status") != "PASS":
        failures.append("water analyst benchmark gate failed")

    container_smoke = subprocess.run(
        [sys.executable, str(ROOT / "tests" / "smoke" / "test_container_release.py"), "--dry-run"],
        cwd=ROOT, text=True, capture_output=True,
    )
    try:
        container_smoke_report = json.loads(container_smoke.stdout)
    except json.JSONDecodeError:
        container_smoke_report = {"status": "FAIL"}
    if container_smoke.returncode or container_smoke_report.get("status") != "DRY_RUN":
        failures.append("container smoke contract failed")

    bundle_process = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_private_container_bundle.py"), "--dry-run"],
        cwd=ROOT, text=True, capture_output=True,
    )
    try:
        bundle_contract = json.loads(bundle_process.stdout)
    except json.JSONDecodeError:
        bundle_contract = {"visibility": "invalid"}
    if bundle_process.returncode or bundle_contract.get("visibility") != "private":
        failures.append("private container bundle contract failed")

    deployment_doc = (ROOT / "docs" / "container_deployment.md").read_text(encoding="utf-8")
    recovery_doc = (ROOT / "docs" / "container_upgrade_and_recovery.md").read_text(encoding="utf-8")
    if "scripts/up.ps1" not in deployment_doc or "scripts/up.sh" not in deployment_doc:
        failures.append("container documentation has no canonical one-command launchers")
    if "--volumes" not in recovery_doc or "backup" not in recovery_doc.casefold():
        failures.append("container recovery warnings are incomplete")

    report = {
        "status": "PASS" if not failures else "FAIL",
        "git_commit": git("rev-parse", "HEAD"),
        "branch": git("branch", "--show-current"),
        "required_files": len(REQUIRED_FILES),
        "tracked_files": len(tracked),
        "env_template_keys": len(template),
        "env_ignored": ignored,
        "clean_required": args.require_clean,
        "water_analyst_benchmark": water_benchmark,
        "container_smoke_contract": container_smoke_report,
        "private_bundle_contract": bundle_contract,
        "operational_contract": {
            "status": "PASS" if not operational_failures else "FAIL",
            "basin_count": len(NATIONAL_BASIN_IDS),
            "models": ["gfs", "aifs"],
            "failures": operational_failures,
        },
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
