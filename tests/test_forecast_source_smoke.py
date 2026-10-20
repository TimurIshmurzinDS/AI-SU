from __future__ import annotations

import importlib.util
import json
from datetime import UTC, datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "smoke_forecast_sources.py"


def _module():
    spec = importlib.util.spec_from_file_location("smoke_forecast_sources", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_saved_smoke_output_redacts_credentials_and_query_values():
    module = _module()
    saved = json.loads(
        (ROOT / "AI-For-Energy-parser/tests/fixtures/forecast/smoke_output.json").read_text(
            encoding="utf-8"
        )
    )

    clean = module.sanitize_report(saved)
    rendered = json.dumps(clean)

    assert "private-token" not in rendered
    assert "token=%3Credacted%3E" in rendered
    assert clean["providers"][0]["source_url"].startswith("https://nomads.ncep.noaa.gov/")


def test_contract_drift_fails_clearly_without_downloading_grids():
    module = _module()

    class EmptyAdapter:
        model_id = "gfs"
        index_url = "https://nomads.ncep.noaa.gov/index"

        def discover_runs(self, _now):
            return []

        def acquire(self, *_args):
            raise AssertionError("smoke must not acquire grids")

    report = module.run_discovery_smoke(
        [EmptyAdapter()], datetime(2026, 10, 20, tzinfo=UTC)
    )

    assert report["status"] == "FAIL"
    assert report["errors"] == ["gfs: no runs discovered (contract drift or source delay)"]
