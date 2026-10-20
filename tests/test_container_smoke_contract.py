import json
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
HARNESS = ROOT / "tests" / "smoke" / "test_container_release.py"


def test_smoke_dry_run_declares_release_and_persistence_checks():
    result = subprocess.run(
        [sys.executable, str(HARNESS), "--dry-run"],
        cwd=ROOT, text=True, capture_output=True, check=True,
    )
    report = json.loads(result.stdout)
    assert report["status"] == "DRY_RUN"
    assert set(report["checks"]) >= {
        "health", "readiness", "spa", "eight_basin_map_catalog",
        "database_persistence", "artifact_persistence",
    }


def test_smoke_cleanup_is_bounded_and_failure_collects_logs():
    source = HARNESS.read_text(encoding="utf-8")
    assert 'startswith("ai-su-smoke-")' in source
    assert '"--volumes"' in source
    assert '"logs", "--tail"' in source
    assert "readiness timeout" in source
    assert "ai_su_smoke_sentinel" in source
    assert '"AI_SU_PORT": str(port)' in source
    assert '"APP_DB_PORT": str(port + 1)' in source
    assert '"DWH_DB_PORT": str(port + 2)' in source


def test_cross_platform_smoke_launchers_are_present():
    ps = (ROOT / "scripts" / "smoke_container_release.ps1").read_text(encoding="utf-8")
    sh = (ROOT / "scripts" / "smoke_container_release.sh").read_text(encoding="utf-8")
    assert "test_container_release.py" in ps
    assert "test_container_release.py" in sh
    assert "--cleanup" in ps and "--cleanup" in sh
