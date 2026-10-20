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
    "README.md",
    "docker-compose.yml",
    "requirements-all.txt",
    "requirements-local-model.txt",
    "scripts/bootstrap_windows.ps1",
    "scripts/bootstrap_ubuntu.sh",
    "scripts/install_windows.ps1",
    "scripts/install_ubuntu.sh",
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

    missing_files = [item for item in REQUIRED_FILES if not (ROOT / item).is_file()]
    failures.extend(f"missing required file: {item}" for item in missing_files)

    template = dotenv_values(ROOT / ".env.example")
    missing_env = [key for key in REQUIRED_ENV_KEYS if key not in template]
    failures.extend(f"missing .env.example key: {key}" for key in missing_env)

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
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if failures:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
