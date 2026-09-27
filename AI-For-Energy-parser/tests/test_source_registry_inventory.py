from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from src.sources.registry import SourceRegistry


def test_registry_exposes_only_measured_assets_and_truthful_adapters():
    catalog = SimpleNamespace(iter_assets=lambda: iter([
        SimpleNamespace(source_name="KEGOC", retrieved_at=datetime(2025, 1, 1, tzinfo=timezone.utc)),
    ]))
    sources = {item["source_id"]: item for item in SourceRegistry(catalog).list_sources()}
    assert sources["kegoc"]["status"] == "RAW_ONLY"
    assert sources["kegoc"]["asset_count"] == 1
    assert sources["kegoc"]["record_count"] is None
    assert sources["hydrolakes"]["status"] == "NEVER_RUN"
    assert sources["hydrolakes"]["enabled"] is True
    assert sources["global_dam_watch"]["status"] == "BLOCKED"
    assert sources["global_hydropower_tracker"]["status"] == "BLOCKED"
    assert sources["copernicus"]["status"] == "NEVER_RUN"
    assert sources["nisvr"]["status"] == "EXCLUDED"
    assert sources["nisvr"]["enabled"] is False
    assert sources["nisvr"]["automation_policy"] == "LOCAL_EXPORT_ONLY"
