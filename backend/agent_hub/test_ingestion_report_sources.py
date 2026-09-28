from unittest.mock import patch

from backend.agent_hub import ingestion_report, runner


def test_report_source_registry_uses_live_inventory_and_excludes_nisvr() -> None:
    inventory = [
        {"source_id": "kegoc", "name": "KEGOC", "wave": "A", "status": "READY"},
        {"source_id": "hydrolakes", "name": "HydroLAKES", "wave": "B", "status": "REFERENCE_READY"},
        {"source_id": "nisvr", "name": "NISVR", "wave": "A", "status": "EXCLUDED"},
    ]
    with patch.object(runner, "source_inventory", return_value=inventory):
        rows = runner._report_source_registry()
    assert [row["source_id"] for row in rows] == ["kegoc", "hydrolakes"]
    assert rows[1]["status"] == "REFERENCE_READY"


def test_ingestion_report_persists_registry_statuses() -> None:
    registry = [
        {"source_id": "kegoc", "name": "KEGOC", "wave": "A", "status": "READY"},
        {"source_id": "global_dam_watch", "name": "Global Dam Watch", "wave": "B", "status": "BLOCKED"},
    ]
    with patch.object(ingestion_report, "insert_report", side_effect=lambda **kwargs: kwargs):
        report = ingestion_report.create_ingestion_report(
            job_id=1, trigger_type="manual", user_id=None, returncode=0,
            before={}, after={}, sources=[row["source_id"] for row in registry],
            source_registry=registry,
        )
    assert report["content_json"]["source_registry"] == registry
    assert "kegoc [READY]" in report["content_markdown"]
    assert "global_dam_watch [BLOCKED]" in report["content_markdown"]
    assert [row["source_id"] for row in report["source_refs"]] == ["kegoc", "global_dam_watch"]
