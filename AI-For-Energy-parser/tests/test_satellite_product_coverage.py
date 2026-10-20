from src.audit.satellite_product_coverage import audit_satellite_coverage
from src.scope.hydro_scope import BASIN_IDS
from typer.testing import CliRunner

from src.cli import app


def entity(entity_id, basin_id):
    return {"entity_id": entity_id, "basin_ids": [basin_id], "status": "ACTIVE"}


def test_audit_always_reports_all_eight_basins_and_zero_coverage():
    entities = [entity("ili", "BALKHASH_ALAKOL")]
    report = audit_satellite_coverage(
        basin_entities=[], canonical_entities=entities, aois=[], scenes=[], products=[],
        blockers=[], provider_available=True,
    )

    assert set(report["basins"]) == BASIN_IDS
    assert report["basins"]["BALKHASH_ALAKOL"]["canonical_entities"] == 1
    assert set(report["zero_coverage_basins"]) == BASIN_IDS
    assert report["readiness"]["state"] == "NOT_READY"


def test_audit_separates_aoi_scene_product_usable_and_validated_counts():
    report = audit_satellite_coverage(
        basin_entities=[{"basin_id": "IRTYSH", "entity_id": "irtysh"}],
        canonical_entities=[entity("irtysh", "IRTYSH")],
        aois=[{"entity_id": "irtysh", "validation_status": "VALIDATED"}],
        scenes=[{"scene_id": "scene-1", "entity_id": "irtysh"}],
        products=[{
            "artifact_id": "artifact-1", "entity_id": "irtysh",
            "quality_status": "USABLE", "scientific_validation_status": "VALIDATED_REFERENCE",
        }],
        blockers=[], provider_available=True,
    )
    basin = report["basins"]["IRTYSH"]
    assert basin == {
        "canonical_entities": 1,
        "aoi_ready_entities": 1,
        "discovered_scenes": 1,
        "processed_products": 1,
        "usable_products": 1,
        "scientifically_validated_products": 1,
        "blocker_count": 0,
    }


def test_audit_detects_duplicates_orphans_missing_aoi_and_provider_blocker():
    products = [
        {"artifact_id": "dup", "entity_id": "known", "quality_status": "USABLE",
         "scientific_validation_status": "VALIDATED_REFERENCE"},
        {"artifact_id": "dup", "entity_id": "known", "quality_status": "USABLE",
         "scientific_validation_status": "VALIDATED_REFERENCE"},
        {"artifact_id": "orphan", "entity_id": "missing", "quality_status": "USABLE",
         "scientific_validation_status": "VALIDATED_REFERENCE"},
    ]
    report = audit_satellite_coverage(
        basin_entities=[], canonical_entities=[entity("known", "ISHIM")], aois=[], scenes=[],
        products=products, blockers=[{"entity_id": "known", "code": "NO_RECENT_SCENE"}],
        provider_available=False,
    )

    assert report["duplicates"] == [{"artifact_id": "dup", "occurrences": 2}]
    assert report["orphan_product_ids"] == ["orphan"]
    assert report["missing_aoi_entity_ids"] == ["known"]
    assert "SATELLITE_PROVIDER_UNAVAILABLE" in report["readiness"]["blockers"]
    assert report["readiness"]["state"] == "NOT_READY"


def test_satellite_coverage_cli_writes_machine_readable_report(tmp_path):
    snapshot = tmp_path / "snapshot.json"
    output = tmp_path / "report.json"
    snapshot.write_text(
        '{"basin_entities": [], "canonical_entities": [], "aois": [], '
        '"scenes": [], "products": [], "blockers": [], "provider_available": false}',
        encoding="utf-8",
    )
    result = CliRunner().invoke(
        app,
        ["satellite-coverage-audit", "--snapshot", str(snapshot), "--output", str(output)],
    )
    assert result.exit_code == 0, result.output
    assert '"scope": "KAZAKHSTAN_EIGHT_WATER_BASINS"' in output.read_text(encoding="utf-8")
